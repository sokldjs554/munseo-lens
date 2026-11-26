"""Korean document OCR and evidence-linked key information extraction."""
import argparse
import csv
import io
import json
import math
import os
import re
import subprocess
import tempfile
import unicodedata
from contextlib import closing
from datetime import date
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
VARIANTS = ('baseline', 'improved', 'onnx', 'int8', 'receipt')
MAX_PIXELS = 16_000_000
FIELD_LABELS = {'issuer': '발행처', 'date': '발행일', 'amount': '합계'}
ROLES = {'field', 'title', 'item', 'total'}


def _check_size(width, height):
    if width < 1 or height < 1 or width * height > MAX_PIXELS:
        raise ValueError(f'Image must contain between 1 and {MAX_PIXELS} pixels.')


def _prepare_image(image):
    _check_size(*image.size)
    image = ImageOps.exif_transpose(image)
    if 'A' in image.getbands() or 'transparency' in image.info:
        rgba = image.convert('RGBA')
        background = Image.new('RGB', rgba.size, 'white')
        background.paste(rgba, mask=rgba.getchannel('A'))
        return background
    return image.convert('RGB')


def _parse_ocr(tsv, plain, size):
    lines = {}
    for row in csv.DictReader(io.StringIO(tsv), delimiter='\t', quoting=csv.QUOTE_NONE):
        level = row['level']
        if level not in ('4', '5'):
            continue
        key = tuple(row[name] for name in ('page_num', 'block_num', 'par_num', 'line_num'))
        if level == '4':
            x, y, w, h = (int(row[name]) for name in ('left', 'top', 'width', 'height'))
            box = [max(0, x), max(0, y), min(size[0], x+w), min(size[1], y+h)]
            lines[key] = (box, [])
        elif key in lines and row['text'].strip():
            lines[key][1].append((row['text'].strip(), float(row['conf'])))

    # Tesseract may split one Korean word into several TSV tokens. Its TXT
    # renderer preserves Korean spacing; match strings before transferring it.
    spaced_lines = {}
    for line in plain.splitlines():
        line = line.strip()
        if line:
            spaced_lines.setdefault(''.join(line.split()), line)
    regions = []
    for box, words in lines.values():
        if not words or box[2] <= box[0] or box[3] <= box[1]:
            continue
        raw = ' '.join(word for word, _ in words)
        conf = sum(len(word) * score for word, score in words) / sum(len(word) for word, _ in words)
        regions.append({'box': box, 'text': spaced_lines.get(''.join(raw.split()), raw),
                        'confidence': round(max(0., min(1., conf / 100)), 4)})
    return regions


def ocr_regions(image, variant='improved'):
    """Return Tesseract's line boxes and text in displayed image coordinates."""
    if variant not in VARIANTS:
        raise ValueError(f'Unknown variant {variant}')
    if variant == 'receipt':
        from doclab.receipt import receipt_passes
        return receipt_passes(_prepare_image(image))[0]
    return _tesseract(_prepare_image(image))


def _tesseract(image, psm=6, language='kor'):
    tessdata = Path(os.environ.get('MUNSEO_TESSDATA', ROOT / 'assets/tessdata'))
    if not (tessdata / 'kor.traineddata').is_file():
        raise RuntimeError('Missing Korean OCR model. Run python scripts/fetch_tessdata.py.')
    payload = io.BytesIO()
    image.save(payload, format='PNG')
    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp) / 'ocr'
        command = ['tesseract', 'stdin', str(base), '--tessdata-dir', str(tessdata), '-l', language,
                   '--oem', '1', '--psm', str(psm), '-c', 'tessedit_create_tsv=1', '-c', 'tessedit_create_txt=1']
        try:
            completed = subprocess.run(command, input=payload.getvalue(), capture_output=True, timeout=45,
                                       env={**os.environ, 'OMP_THREAD_LIMIT': '1'})
        except FileNotFoundError as exc:
            raise RuntimeError('Install the Tesseract OCR executable (version 5).') from exc
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError('OCR exceeded its 45-second limit.') from exc
        if completed.returncode:
            raise RuntimeError('Tesseract OCR failed: ' + completed.stderr.decode(errors='replace')[-400:].strip())
        return _parse_ocr(base.with_suffix('.tsv').read_text('utf-8'),
                          base.with_suffix('.txt').read_text('utf-8'), image.size)


def _value(field, text, improved):
    if field == 'issuer':
        if not re.search('[가-힣A-Za-z]', text) or len(text) > 80:
            return None
        # In this schema Korean issuer identifiers are stored without spaces.
        if improved and re.fullmatch(r'[가-힣\s]+', text):
            return ''.join(text.split())
        return text
    if field == 'date':
        pattern = r'(\d{4})[-./](\d{1,2})[-./](\d{1,2})' if improved else r'(\d{4})-(\d{2})-(\d{2})'
        match = re.fullmatch(pattern, text)
        if match:
            try:
                return date(*(int(n) for n in match.groups())).isoformat()
            except ValueError:
                pass
        return None
    match = re.fullmatch(r'(?:₩)?(\d{1,3}(?:,\d{3})+|\d+)(?:원)?', text)
    return str(int(match[1].replace(',', ''))) if match and len(match[1]) <= 24 else None


def _candidates(field, region, improved):
    text = region['text'].strip()
    label = FIELD_LABELS[field]
    expected_role = 'total' if field == 'amount' else 'field'
    role_matches = region['role'] == expected_role
    if improved:
        text = unicodedata.normalize('NFKC', text)
        label_pattern = r'\s*'.join(label)
        match = re.fullmatch(label_pattern + r'\s*[:|]?\s*(.+)', text)
    else:
        match = re.fullmatch(label + r'\s*:?\s*(.+)', text)
    if match:
        value_text = match[1].strip()
        if improved and field != 'issuer':
            value_text = ''.join(value_text.split())
        value = _value(field, value_text, improved)
        if value is not None:
            return (3 + int(improved and role_matches), value)
    if improved and role_matches and field != 'issuer':
        # A damaged label can still accompany a distinctive date or a currency
        # value on a predicted total line. Reject other numbers before the value.
        compact = ''.join(text.split())
        fallback = (r'[^\d]{0,8}(\d{4}[-./]\d{1,2}[-./]\d{1,2})' if field == 'date'
                    else r'[^\d]{0,8}(\d[\d,]*원)')
        match = re.fullmatch(fallback, compact)
        if match:
            value = _value(field, match[1], True)
            if value is not None:
                return (1, value)
    return None


def extract_fields(regions, variant='improved'):
    """Select values with traceable evidence; abstain on conflicting top candidates."""
    if variant not in VARIANTS:
        raise ValueError(f'Unknown variant {variant}')
    if variant == 'receipt':
        from doclab.receipt import extract_receipt
        return extract_receipt([regions])[:3]
    fields = dict.fromkeys(FIELD_LABELS)
    evidence = dict.fromkeys(FIELD_LABELS)
    warnings = []
    for field in FIELD_LABELS:
        candidates = []
        for i, region in enumerate(regions):
            candidate = _candidates(field, region, variant != 'baseline')
            if candidate is not None:
                rank, value = candidate
                candidates.append((rank, value, region['confidence'], i))
        if not candidates:
            warnings.append(f'missing_{field}')
            continue
        best_rank = max(c[0] for c in candidates)
        finalists = [c for c in candidates if c[0] == best_rank]
        if len({c[1] for c in finalists}) > 1:
            warnings.append(f'ambiguous_{field}')
            continue
        rank, value, confidence, index = max(finalists, key=lambda c: (c[2], -c[3]))
        fields[field], evidence[field] = value, index
        if rank == 1:
            warnings.append(f'role_fallback_{field}')
        if confidence < 0.70:
            warnings.append(f'low_confidence_{field}')
    # Check only pages whose detected item rows all expose a quantity and a
    # KRW line amount. Missing OCR rows or tax/discount rows can cause alerts.
    if fields['amount'] is not None and regions[evidence['amount']]['confidence'] >= 0.70:
        items = [r for r in regions if r['role'] == 'item']
        amounts = []
        for item in items:
            text = unicodedata.normalize('NFKC', item['text'])
            match = re.search(r'\d+\s*개\s+([\d,]+)\s*원\s*$', text)
            amount = _value('amount', match[1], True) if match else None
            if item['confidence'] < 0.70 or amount is None:
                break
            amounts.append(int(amount))
        if amounts and len(amounts) == len(items) and sum(amounts) != int(fields['amount']):
            warnings.append('amount_item_sum_mismatch')
    return fields, evidence, warnings


def run_pipeline(image, variant='improved', predictor=None, *, regions=None):
    if variant not in VARIANTS:
        raise ValueError(f'Unknown variant {variant}')
    image = _prepare_image(image)
    if variant == 'receipt':
        from doclab.receipt import run_receipt
        return run_receipt(image, predictor, regions=regions)
    regions = ocr_regions(image, variant) if regions is None else regions
    regions = [dict(region) for region in regions]
    if regions:
        if predictor is None:
            from doclab.model import LayoutPredictor
            predictor = LayoutPredictor(variant=variant)
        labels = predictor.predict(image, [r['box'] for r in regions])
        if len(labels) != len(regions) or any(label not in ROLES for label in labels):
            raise RuntimeError('Invalid layout predictor output.')
        for r, label in zip(regions, labels):
            r['role'] = label
    fields, evidence, warnings = extract_fields(regions, variant)
    if not regions:
        warnings.insert(0, 'no_text_detected')
    return {'width': image.width, 'height': image.height, 'variant': variant, 'regions': regions,
            'fields': fields, 'evidence': evidence, 'warnings': warnings}


def iter_pages(path, dpi=150):
    path = Path(path)
    if path.suffix.lower() != '.pdf':
        with Image.open(path) as image:
            yield _prepare_image(image)
        return
    import pypdfium2 as pdfium
    if not 72 <= dpi <= 300:
        raise ValueError('PDF resolution must be 72–300 DPI.')
    with closing(pdfium.PdfDocument(path)) as document:
        for i in range(len(document)):
            page = document[i]
            try:
                scale = dpi / 72
                _check_size(*(math.ceil(dim * scale) for dim in page.get_size()))
                bitmap = page.render(scale=scale)
                try:
                    image = bitmap.to_pil().convert('RGB')
                finally:
                    bitmap.close()
            finally:
                page.close()
            yield image


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('--variant', choices=VARIANTS, default='improved')
    parser.add_argument('--dpi', type=int, default=150, help='PDF rasterization DPI (72–300)')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args(argv)
    try:
        from doclab.model import LayoutPredictor
        predictor = LayoutPredictor(variant='int8' if args.variant == 'receipt' else args.variant)
        pages = [dict(page=i, **run_pipeline(image, args.variant, predictor))
                 for i, image in enumerate(iter_pages(args.input, args.dpi), 1)]
        report = json.dumps({'pages': pages}, ensure_ascii=False, indent=2) + '\n'
        if args.output:
            args.output.write_text(report, encoding='utf-8')
        else:
            print(report, end='')
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(1, f'{parser.prog}: {exc}\n')


if __name__ == '__main__':
    main()
