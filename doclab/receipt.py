"""Photo-specific receipt OCR and evidence-preserving candidate fusion."""
import math
import re
import unicodedata
from collections import defaultdict
from datetime import date

import numpy as np
from PIL import Image, ImageFilter, ImageOps
from scipy import ndimage

from .pipeline import _prepare_image, _tesseract


def paper_box(image):
    """Locate the largest bright component, or use the full frame."""
    thumb = image.convert('L')
    thumb.thumbnail((384, 384))
    pixels = np.asarray(thumb)
    hist = np.bincount(pixels.ravel(), minlength=256).astype(float)
    weight = hist.cumsum()
    moment = (hist * np.arange(256)).cumsum()
    denominator = weight * (weight[-1] - weight)
    score = np.divide((moment[-1] / weight[-1] * weight - moment) ** 2,
                      denominator, out=np.zeros(256), where=denominator > 0)
    mask = ndimage.binary_closing(pixels > score.argmax(), iterations=3)
    labels, n = ndimage.label(mask)
    full = (0, 0, image.width, image.height)
    if not n:
        return full
    counts = np.bincount(labels.ravel())
    counts[0] = 0
    y, x = np.where(labels == counts.argmax())
    w, h = int(np.ptp(x)) + 1, int(np.ptp(y)) + 1
    if len(x) < pixels.size * .12 or len(x) < w * h * .55:
        return full
    sx, sy = image.width / thumb.width, image.height / thumb.height
    return (max(0, int((x.min()-2)*sx)), max(0, int((y.min()-2)*sy)),
            min(image.width, math.ceil((x.max()+3)*sx)), min(image.height, math.ceil((y.max()+3)*sy)))


def _read(crop, angle, box, mode, psm, language):
    """Map every OCR rectangle through stretch, crop, and right-angle rotations."""
    patch = crop.rotate(angle, expand=True)
    w, h = patch.size
    inner = (0, 0, w, h)
    if mode == 'thick':
        inner = (int(.038*w), int(.02*h), max(int(.961*w), 1), max(int(.985*h), 1))
    patch = patch.crop(inner)
    if mode != 'raw':
        bg = np.asarray(patch.filter(ImageFilter.GaussianBlur(max(10, w/50))))
        leveled = 235 * np.asarray(patch, dtype=np.float32) / np.maximum(bg, 1)
        patch = ImageOps.autocontrast(Image.fromarray(leveled.clip(0,255).astype('uint8')), cutoff=(1,1))
    if mode == 'thick':
        patch = patch.filter(ImageFilter.MinFilter(3))
        patch = patch.resize((max(1, round(patch.width*1.6)), patch.height), Image.Resampling.LANCZOS)
    patch.thumbnail((2400, 2600), Image.Resampling.LANCZOS)
    scale_x = (inner[2]-inner[0])/patch.width
    scale_y = (inner[3]-inner[1])/patch.height
    regions = _tesseract(patch, psm, language)
    for region in regions:
        x1,y1,x2,y2 = region['box']
        x1,x2 = inner[0]+x1*scale_x, inner[0]+x2*scale_x
        y1,y2 = inner[1]+y1*scale_y, inner[1]+y2*scale_y
        if angle == 90:
            x1,y1,x2,y2 = crop.width-y2,x1,crop.width-y1,x2
        elif angle == 270:
            x1,y1,x2,y2 = y1,crop.height-x2,y2,crop.height-x1
        elif angle == 180:
            x1,y1,x2,y2 = crop.width-x2,crop.height-y2,crop.width-x1,crop.height-y1
        region['box'] = [box[0]+math.floor(x1), box[1]+math.floor(y1),
                         box[0]+math.ceil(x2), box[1]+math.ceil(y2)]
        region['ocr_pass'] = f'{mode}-{psm}-{language}'
    return regions


def _compact(text):
    return ''.join(unicodedata.normalize('NFKC', text).split())


def _orientation_score(regions):
    text = _compact(' '.join(r['text'] for r in regions))
    words = re.findall(r'영수증|결제|카드|구매|합계|금액|수량|할인|주문|가맹|부가세|승인|20\d\d[-./]\d{1,2}[-./]\d{1,2}', text)
    return len(words), sum(r['confidence'] * len(r['text']) for r in regions)


def receipt_passes(image):
    box = paper_box(image)
    crop = image.crop(box).convert('L')
    if min(crop.size) < 12 or crop.getextrema()[0] == crop.getextrema()[1]:
        return [[]]
    angle = 90 if crop.width > crop.height * 1.2 else 0
    raw = _read(crop, angle, box, 'raw', 6, 'kor')
    if angle == 90 or _orientation_score(raw)[0] < 2:
        other = (angle+180)%360
        alternative = _read(crop, other, box, 'raw', 6, 'kor')
        if _orientation_score(alternative) > _orientation_score(raw):
            raw, angle = alternative, other
    result = [raw]
    for mode, psm, language in [('norm',4,'kor'), ('thick',6,'kor+eng'), ('norm',11,'kor')]:
        result.append(_read(crop, angle, box, mode, psm, language))
    # Reassemble sparse fragments using OCR-frame axes even when the displayed
    # photograph is sideways. Image-space evidence remains in the original frame.
    result[-1] = _join_rows(result[-1], angle)
    result = [_adjacent_totals(rows, angle) for rows in result]
    fields, _, _, _ = extract_receipt(result)
    if fields['date'] is None:
        # Latin OCR often separates the printed digits of Korean date/time rows.
        result.append(_read(crop, angle, box, 'norm', 6, 'eng'))
    return result


def _upright(region, angle):
    x,y,r,b = region['box']
    if angle == 90:
        return y,-r,b,-x
    if angle == 180:
        return -r,-b,-x,-y
    if angle == 270:
        return -b,x,-y,r
    return x,y,r,b


def _adjacent_totals(regions, angle):
    ordered = sorted(regions, key=lambda r: _upright(r, angle)[1])
    extra = []
    for anchor, following in zip(ordered, ordered[1:]):
        anchor_text = _compact(anchor['text']).strip(':：')
        if not any(pattern.fullmatch(anchor_text) for _,pattern in TOTALS):
            continue
        if not re.fullmatch(r'(?:₩|￦|\\)?\s*\d[\d,.\s]*원?', following['text'].strip()):
            continue
        x,y,right,bottom = _upright(anchor,angle)
        xx,yy,rr,bb = _upright(following,angle)
        if not 0 <= yy-bottom <= 1.3*max(bottom-y,bb-yy):
            continue
        if min(right,rr) < max(x,xx) and abs(right-rr)>2*(bottom-y):
            continue
        a,b = anchor['box'],following['box']
        extra.append(dict(box=[min(a[0],b[0]),min(a[1],b[1]),max(a[2],b[2]),max(a[3],b[3])],
                          text=anchor['text']+' '+following['text'],
                          confidence=min(anchor['confidence'],following['confidence']),
                          ocr_pass=anchor.get('ocr_pass','rows')+'-adjacent'))
    return regions+extra


def _join_rows(regions, angle=0):
    def upright(region):
        return _upright(region, angle)
    rows = []
    for r in sorted(regions, key=lambda z:(upright(z)[1],upright(z)[0])):
        x,y,right,bottom = upright(r)
        for members in reversed(rows[-4:]):
            a,t,b,d = upright(members[0])
            if min(d,bottom)-max(t,y) >= .52*max(d-t,bottom-y) and all(
                    min(right,upright(m)[2])-max(x,upright(m)[0]) < .2*(right-x) for m in members):
                members.append(r)
                break
        else:
            rows.append([r])
    merged = []
    for members in rows:
        if len(members)==1:
            merged.append(members[0])
            continue
        members.sort(key=lambda m:upright(m)[0])
        boxes = [m['box'] for m in members]
        merged.append(dict(box=[min(b[0] for b in boxes),min(b[1] for b in boxes),
                                max(b[2] for b in boxes),max(b[3] for b in boxes)],
                           text=' '.join(m['text'] for m in members),
                           confidence=min(m['confidence'] for m in members),ocr_pass=members[0].get('ocr_pass','sparse')))
    return merged


DATE = re.compile(r'(?<!\d)((?:19|20)\d\d|\d{2})\s*[-./년]\s*(\d{1,2})\s*[-./월]\s*(\d{1,2})(?!\d)')
AMOUNT = re.compile(r'(?<![\d.,])(?:\d{1,3}(?:\s*[,\.]\s*\d{3})+|\d{2,10})(?![\d.,])')
TOTALS = (
    (5, re.compile('실결제|최종결제|결제금액|결제액|청구금액|카드청구|받을금액|받으실금액|지불금액|승인금액|신용승인금액')),
    (4, re.compile('총합계|총금액|총액|합계|결제합계|주문합계')),
    (3, re.compile('신용카드|카드결제|현금결제|결제금|결제액')),
)
EXCLUDE = re.compile('할인|적립|포인트|공급가|부가세|과세|면세|거스름|받은돈|잔액|소계|취소|영수증재발행')


def _candidate(region):
    text = unicodedata.normalize('NFKC',region['text'])
    compact = _compact(text)
    if not re.search('유효기간|만료|교환기간|발행기한',compact):
        for m in DATE.finditer(text):
            year, month, day = map(int,m.groups())
            if len(m[1]) == 2:
                if not re.search(r'거래|결제|구매|발행|주문|접수|\d{1,2}\s*:\s*\d{2}',text):
                    continue
                year += 2000 if year < 80 else 1900
            try:
                value = date(year,month,day).isoformat()
            except ValueError:
                continue
            explicit = bool(re.search('거래일|결제일|구매|발행일|주문|접수',compact))
            yield 'date',value,2+int(explicit),region
    issuer = re.search(r'(?:발행처|상호명?)\s*[:：]\s*([가-힣A-Za-z][가-힣A-Za-z0-9 ()]{1,39})',text)
    if issuer:
        yield 'issuer',issuer[1].strip(),3,region
    if EXCLUDE.search(compact) and not re.search('할인후|최종결제|실결제', compact):
        return
    for rank, pattern in TOTALS:
        label = pattern.search(compact)
        if not label:
            continue
        # The amount must occur after its semantic anchor; never return an
        # approval number, card identifier, date or negative discount.
        end = [i for i,c in enumerate(text) if not c.isspace()][label.end()-1]
        tail = text[end+1:]
        if re.search(r'번호|\*\*|\d[:/\-]\d|%|[\-−]\d',tail):
            return
        values = []
        for m in AMOUNT.finditer(tail):
            numeric = re.sub(r'\D','',m[0])
            if len(numeric) > 9 or len(numeric)>1 and numeric[0]=='0':
                continue
            values.append(str(int(numeric)))
        if len(set(values)) == 1:
            yield 'amount',values[0],rank,region
        return


def extract_receipt(passes):
    candidates = defaultdict(list)
    for pass_index, regions in enumerate(passes):
        for region in regions:
            for field,value,rank,source in _candidate(region):
                candidates[field].append((value,rank,pass_index,source))
    fields, evidence = dict.fromkeys(('issuer','date','amount')), dict.fromkeys(('issuer','date','amount'))
    warnings = []
    selected = list(passes[0]) if passes else []
    for field in fields:
        options = candidates[field]
        if not options:
            warnings.append(f'missing_{field}')
            continue
        buckets = defaultdict(list)
        for option in options:
            buckets[option[0]].append(option)
        def priority(rows):
            # A higher semantic class wins on monetary fields. Within class,
            # favor agreement from independently preprocessed OCR passes.
            tier = max(r[1] for r in rows)
            support = len({r[2] for r in rows})
            return (tier,support) if field == 'amount' else (support,tier)
        best = max(priority(rows) for rows in buckets.values())
        winners = [value for value,rows in buckets.items() if priority(rows)==best]
        if len(winners)>1:
            warnings.append(f'ambiguous_{field}')
            continue
        value = winners[0]
        _,_,_,source = max(buckets[value], key=lambda v:(v[1],v[3]['confidence']))
        if source not in selected:
            selected.append(source)
        fields[field],evidence[field] = value,selected.index(source)
        if len(buckets)>1:
            warnings.append(f'competing_{field}')
        if source['confidence']<.7:
            warnings.append(f'low_confidence_{field}')
    return fields,evidence,warnings,selected


def run_receipt(image, predictor=None, *, regions=None):
    image = _prepare_image(image)
    passes = receipt_passes(image) if regions is None else [regions]
    fields,evidence,warnings,selected = extract_receipt(passes)
    selected = [dict(r) for r in selected]
    if selected:
        if predictor is None:
            from .model import LayoutPredictor
            predictor = LayoutPredictor('int8')
        for region, role in zip(selected,predictor.predict(image,[r['box'] for r in selected]),strict=True):
            region['role'] = role
    else:
        warnings.insert(0,'no_text_detected')
    return dict(width=image.width,height=image.height,variant='receipt',regions=selected,
                fields=fields,evidence=evidence,warnings=warnings)
