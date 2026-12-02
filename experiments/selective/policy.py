"""Image-only selective regional OCR. The native pass is shared by all three arms."""
import re
import unicodedata

from doclab.forms import FormsReader, scaled_regions
from doclab.learned_kie import DATE, FIELDS
from doclab.pipeline import _prepare_image, _tesseract, _value
from experiments.columns.infer import column_blocks


# Labels name the issuer, transaction date, or payable total. Whole-label and
# whole-value matching prevents a keyword inside a subtotal or due date from voting.
LABELS = {
    'issuer': ('발행처', '발급처', '발행업체', '공급자명', '공급자', '공급업체', '판매자',
               '판매처', '판매농가', '가맹점명', '상호명', '상호', '매장명', '운송사', '담당업체',
               '제작처', '대여업체'),
    'date': ('발행일자', '발행일', '발급일', '거래일자', '거래일', '작성일자', '작성일',
             '결제일자', '결제일', '구매일', '접수일', '계약일', '작업일', '주문일'),
    'amount': ('최종결제금액', '최종결제액', '최종금액', '최종합계', '실결제금액', '실결제액',
               '총결제금액', '총결제액', '결제금액', '결제액', '청구금액', '청구액', '청구합계',
               '카드결제금액', '카드결제액', '현금결제금액', '현금결제액', '지급금액', '지급액', '납부금액', '납부액', '받을금액', '대여료합계', '결제합계',
               '합계금액', '총합계', '합계', '총금액', '총액'),
}


def _label_pattern(field):
    options = [r'\s*'.join(map(re.escape, label))
               for label in sorted(LABELS[field], key=len, reverse=True)]
    # A named entity needs a separator from its heading. A number is its own boundary.
    boundary = r'(?=\s|[:|]|$)' if field == 'issuer' else ''
    return re.compile('(?:' + '|'.join(options) + ')' + boundary + r'\s*[:|]?\s*(.*)')


PATTERNS = {field: _label_pattern(field) for field in FIELDS}
NO_NAME = re.compile('공급받|의뢰처|수령처|주문처|이용업체|거래처|구매자|고객|담당자|'
                     '등록번호|사업자번호|전표|주소|발행일|거래일|결제|미기재|미표기|'
                     '미작성|미상|비공개|마스킹|없음|해당없|누락|미확인')
BARE_LABELS = {label for labels in LABELS.values() for label in labels}
MONEY = re.compile(r'(?:₩\s*)?(?:[0-9]{1,3}(?:\s*,\s*[0-9]{3})+|[0-9]+)(?:\s*원)?')
NEGATIVE_SECTIONS = {
    'issuer': re.compile(r'(?:공급받는자|수취인|주문처|구매자|의뢰처|수령처|이용업체)(?:정보|내역)?'),
    'date': re.compile(r'(?:납기|만기|배송|반납|수령예정)(?:정보|내역)?'),
    'amount': re.compile(r'(?:환불|반품|할인|공급가액|과세|면세|소계|취소)(?:정보|내역|명세)?'),
}
ADJUSTMENT = re.compile(r'(?:쿠폰|약정|상품|추가|회원|현장)?(?:할인|할인금액|환불|부가세|부가가치세)[:：]?[−-]?([0-9][0-9,]*)원?')
MIN_CONFIDENCE = .70  # v3's low-confidence warning boundary


def _normalized(text):
    return unicodedata.normalize('NFKC', text).strip()


def _parse(field, text):
    compact = ''.join(text.split())
    if field == 'issuer':
        if (not re.fullmatch(r'[가-힣A-Za-z][가-힣A-Za-z0-9 &().-]{1,46}', text)
                or compact in BARE_LABELS or NO_NAME.search(compact) or re.search(r'\s{3,}', text)):
            return None
        return _value('issuer', text, True)
    if field == 'date':
        match = DATE.fullmatch(compact)
        return _value('date', '-'.join(match.groups()), True) if match else None
    return _value('amount', compact, True) if MONEY.fullmatch(text) else None


def _below(rows, anchor):
    """The closest aligned line under an isolated heading, within two text heights."""
    x, y, right, bottom = rows[anchor]['box']
    eligible = []
    for i, row in enumerate(rows):
        xx, yy, rr, bb = row['box']
        overlap = min(right, rr) - max(x, xx)
        if overlap >= .30 * min(right-x, rr-xx) and 0 <= yy-bottom <= 2*max(bottom-y, bb-yy):
            eligible.append((yy, i))
    if eligible:
        top, closest = min(eligible)
        if sum(abs(yy-top) < .3*(bottom-y) for yy, _ in eligible) == 1:
            return closest
    return None


def _bridges(row, blocks):
    """A native issuer spanning both occupied panel centers may contain two names."""
    x, y, r, b = row['box']
    for left, right in blocks:
        if (min(left[1], right[1]) <= (y+b)/2 <= max(left[3], right[3])
                and x <= (left[0]+left[2])/2 and r >= (right[0]+right[2])/2):
            return True
    return False


def _amount_options(text):
    # A pair of OCR numbers is a possible conflict, never a single longer number.
    tokens = list(MONEY.finditer(text))
    residue = MONEY.sub('', text).strip()
    if not tokens or residue:
        return []
    return [_parse('amount', token[0]) for token in tokens]


def _context_rejection(field, rows, anchor, label, sections):
    if (field, anchor) in sections:
        return 'incompatible_section'
    if field == 'amount' and label in ('합계', '합계금액', '총합계'):
        for row in rows:
            if row['box'][1] <= rows[anchor]['box'][1]:
                continue
            adjustment = ADJUSTMENT.fullmatch(''.join(_normalized(row['text']).split()))
            if adjustment and any(d in '123456789' for d in adjustment[1]):
                return 'total_before_adjustment'
    return None


def _candidates(rows, source, blocks):
    found = {field: [] for field in FIELDS}
    sections = set()
    for i, row in enumerate(rows):
        section = ''.join(_normalized(row['text']).split()).rstrip(':')
        for field, pattern in NEGATIVE_SECTIONS.items():
            if pattern.fullmatch(section):
                sections.add((field, _below(rows, i)))
    for i, row in enumerate(rows):
        text = _normalized(row['text'])
        for field, pattern in PATTERNS.items():
            match = pattern.fullmatch(text)
            if not match:
                continue
            tail = match[1].strip()
            j = i if tail else _below(rows, i)
            if j is None:
                continue
            value_row = rows[j]
            if field == 'issuer' and _bridges(value_row, blocks):
                continue
            value_text = tail or _normalized(value_row['text'])
            if not tail and any(p.fullmatch(value_text) for p in PATTERNS.values()):
                continue
            options = _amount_options(value_text) if field == 'amount' else [_parse(field, value_text)]
            label = ''.join(text[:match.start(1)].split()).rstrip(':|')
            rejection = _context_rejection(field, rows, i, label, sections)
            for value in filter(lambda v: v is not None, options):
                found[field].append(dict(value=value, source=source, row=j, text=value_row['text'],
                                         box=value_row['box'], label_text=row['text'], label_box=row['box'],
                                         rejected=rejection,
                                         confidence=min(row['confidence'], value_row['confidence'])))
    return found


def _decide(candidates):
    if not candidates:
        return None, 'held_no_labelled_value'
    allowed = [c for c in candidates if not c['rejected']]
    if not allowed:
        return None, 'held_' + candidates[0]['rejected']
    if len({c['value'] for c in allowed}) > 1:
        return None, 'held_conflicting_labelled_values'
    # Keep the native evidence whenever it independently clears the threshold.
    for candidate in allowed:
        if candidate['confidence'] >= MIN_CONFIDENCE:
            return candidate, 'supported_' + candidate['source']
    return None, 'held_low_confidence'


def _regional(image, native, blocks, *, keep_partial=False):
    """v3 column_regions with precomputed blocks and actual crop OCR call counting."""
    groups, replaced, calls = [], set(), 0
    for left, right in blocks:
        columns = []
        for box in (left, right):
            calls += 1
            x, y = box[:2]
            lines = _tesseract(image.crop(box))
            columns.append([{**line, 'box': [a+x, b+y, c+x, d+y]}
                            for line in lines for a, b, c, d in [line['box']]])
        if all(columns) or (keep_partial and any(columns)):
            top, bottom = min(left[1], right[1]), max(left[3], right[3])
            replaced.update(i for i, row in enumerate(native)
                            if top <= (row['box'][1] + row['box'][3])/2 < bottom)
            groups.append((top, columns[0]+columns[1]))
    if not groups:
        return native, calls
    groups.extend((row['box'][1], [row]) for i, row in enumerate(native) if i not in replaced)
    return [row for _, lines in sorted(groups, key=lambda group: group[0]) for row in lines], calls


def _proposal(result, field, source):
    index = result['evidence'][field]
    if index is None:
        return None
    row = result['regions'][index]
    origin = source if isinstance(source, str) else source[index]
    return dict(source=origin, row=index, value=result['fields'][field], text=row['text'],
                box=row['box'], confidence=row['confidence'], method=result['field_sources'][field])


def _comparison(result, source, audit):
    for field, value in result['fields'].items():
        evidence = _proposal(result, field, source)
        reason = result['field_sources'][field] if evidence else next(
            (w for w in result['warnings'] if w in ('missing_'+field, 'ambiguous_'+field)), 'held')
        audit['fields'][field] = dict(reason=reason, value=value, candidates=[evidence] if evidence else [])
    return {**result, 'audit': audit}


class Reader:
    """Preload the frozen v3 layout and KIE. predict accepts only a PIL page."""
    def __init__(self, arm):
        if arm not in ('baseline', 'always', 'selective'):
            raise ValueError(f'Unknown arm {arm!r}')
        self.arm = arm
        self.forms = FormsReader()

    def predict(self, image):
        image = _prepare_image(image)
        native = scaled_regions(image, self.forms.scale)
        audit = dict(reread=False, crop_ocr_calls=0, reason='baseline_full_page', fields={})
        if self.arm == 'baseline':
            return _comparison(self.forms.predict(image, lines=native), 'native', audit)

        blocks = column_blocks(image)
        audit['blocks'] = [[list(left), list(right)] for left, right in blocks]
        native_ids = {id(row) for row in native}
        if self.arm == 'always':
            rows, calls = _regional(image, native, blocks)
            audit.update(reread=bool(calls), crop_ocr_calls=calls,
                         reason='always_detected_blocks' if blocks else 'no_column_geometry')
            origins = ['native' if id(row) in native_ids else 'columns' for row in rows]
            return _comparison(self.forms.predict(image, lines=rows), origins, audit)

        original = self.forms.predict(image, lines=native)
        candidates = _candidates(original['regions'], 'native', blocks)
        decisions = {field: _decide(candidates[field])[1] for field in FIELDS}
        unresolved = [f for f in FIELDS if decisions[f].startswith('held_')]
        eligible = [f for f in unresolved if 'conflict' not in decisions[f]]
        audit['unresolved_native_fields'] = unresolved
        audit['reread_eligible_fields'] = eligible
        audit['reason'] = ('no_column_geometry' if not blocks else
                           'native_conflicts_held' if unresolved and not eligible else
                           'native_fields_resolved' if not eligible else 'unresolved_fields_with_columns')
        views = {'native': original}
        result = original
        origins = None
        if blocks and eligible:
            rows, calls = _regional(image, native, blocks, keep_partial=True)
            audit.update(reread=bool(calls), crop_ocr_calls=calls)
            if rows is not native:
                result = self.forms.predict(image, lines=rows)
                views['columns'] = result
                origins = ['native' if id(row) in native_ids else 'columns' for row in rows]
                regional = _candidates(result['regions'], 'columns', blocks)
                for field in FIELDS:
                    for candidate in regional[field]:
                        # v3 carries untouched native rows outside the reread bands. Only
                        # count the same native evidence again if its label context changed.
                        if origins[candidate['row']] == 'native' and any(
                            all(original_c[k] == candidate[k] for k in
                                ('value', 'box', 'text', 'label_box', 'label_text', 'rejected'))
                            for original_c in candidates[field]
                        ):
                            continue
                        candidates[field].append(candidate)

        regions = list(result['regions'])
        fields, evidence, sources, warnings = {}, {}, {}, []
        if not regions:
            warnings.append('no_text_detected')
        for field in FIELDS:
            chosen, reason = _decide(candidates[field])
            native_proposal = _proposal(original, field, 'native')
            columns_proposal = _proposal(result, field, origins) if origins is not None else None
            if (native_proposal and columns_proposal and
                    native_proposal['value'] != columns_proposal['value']):
                chosen, reason = None, 'held_conflicting_reader_values'
            value = chosen['value'] if chosen else None
            index = None
            if chosen:
                row = views[chosen['source']]['regions'][chosen['row']]
                index = next((i for i, r in enumerate(regions)
                              if r['box'] == row['box'] and r['text'] == row['text']), None)
                if index is None:
                    index = len(regions)
                    regions.append(row)
            else:
                warnings.append(('ambiguous_' if 'conflict' in reason else 'missing_') + field)
            fields[field], evidence[field] = value, index
            sources[field] = chosen['source'] if chosen else 'none'
            audit['fields'][field] = dict(reason=reason, value=value, candidates=candidates[field],
                                          native_proposal=native_proposal, columns_proposal=columns_proposal)
        return {**result, 'regions': regions, 'fields': fields, 'evidence': evidence,
                'field_sources': sources, 'warnings': warnings, 'span_evidence': {},
                'field_method': 'selective_labelled_evidence', 'audit': audit}
