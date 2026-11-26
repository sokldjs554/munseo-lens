import json
import threading
from http.client import HTTPConnection
from pathlib import Path

from PIL import Image

from doclab.pipeline import extract_fields, iter_pages, ocr_regions, run_pipeline
from doclab.service import Handler, LocalServer

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / 'data/images/train-receipt-000.png'


def row(text, role='field', confidence=.95):
    return {'box': [0, 0, 40, 20], 'text': text, 'role': role, 'confidence': confidence}


def test_improved_kie_dates_amounts_and_evidence():
    items = [row('발 행 처 누 리 상 사'), row('발행일 2024.2.29'), row('항목 2개 5,000원', 'item'),
             row('금액 5,000원', 'total', .58)]
    fields, evidence, warnings = extract_fields(items)
    assert fields == {'issuer': '누리상사', 'date': '2024-02-29', 'amount': '5000'}
    assert evidence == {'issuer': 0, 'date': 1, 'amount': 3}
    assert warnings == ['role_fallback_amount', 'low_confidence_amount']
    baseline, _, _ = extract_fields(items, 'baseline')
    assert baseline == dict.fromkeys(fields)


def test_conflict_and_invalid_date_abstain():
    fields, evidence, warnings = extract_fields([row('합계 1,000원', 'total'), row('합계 1,100원', 'total'),
                                                row('발행일 2023-02-29'), row('품목 4개 3,100원', 'total')])
    assert fields == evidence == {'issuer': None, 'date': None, 'amount': None}
    assert 'ambiguous_amount' in warnings
    assert 'missing_date' in warnings


def test_item_sum_is_a_review_warning_only():
    line = row('자료 편집 2개 12,000원', 'item')
    total = row('합계 18,000원', 'total')
    fields, evidence, warnings = extract_fields([line, total])
    assert fields['amount'] == '18000' and evidence['amount'] == 1
    assert 'amount_item_sum_mismatch' in warnings
    for additional in (row('검사 1개 6,000원', 'item'), row('판독 불가', 'item'),
                       row('정리 1개 5,000원', 'item', .69)):
        assert 'amount_item_sum_mismatch' not in extract_fields([line, additional, total])[2]


def test_blank_page_and_reusable_regions():
    image = Image.new('RGB', (120, 90), 'white')
    assert 'no_text_detected' in run_pipeline(image)['warnings']
    class Predictor:
        def predict(self, image, boxes):
            return ['total'] * len(boxes)
    region = row('합계 100원')
    assert run_pipeline(image, predictor=Predictor(), regions=[region])['regions'][0]['role'] == 'total'
    assert region['role'] == 'field'


def test_live_ocr_and_multipage_pdf(tmp_path):
    with Image.open(SAMPLE) as original:
        image = original.convert('RGB')
    lines = ocr_regions(image)
    assert any('누리서점' in r['text'] for r in lines)
    assert all(0 <= r['confidence'] <= 1 and 0 <= r['box'][0] < r['box'][2] <= image.width for r in lines)
    blank = Image.new('RGB', (100, 100), 'white')
    pdf = tmp_path / 'pages.pdf'
    image.save(pdf, save_all=True, append_images=[blank], resolution=72)
    pages = list(iter_pages(pdf, dpi=72))
    assert [p.size for p in pages] == [image.size, blank.size]


def test_live_http_inference_and_invalid_payload():
    with LocalServer(('127.0.0.1', 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            conn = HTTPConnection('127.0.0.1', server.server_port, timeout=20)
            conn.request('POST', '/predict?variant=onnx', SAMPLE.read_bytes(), {'Content-Type': 'image/png'})
            res = conn.getresponse()
            assert res.status == 200
            result = json.loads(res.read())
            assert result['fields'] == {'issuer': '누리서점', 'date': '2023-03-27', 'amount': '127100'}
            assert result['regions'][result['evidence']['amount']]['text'].startswith('합계')
            conn.request('POST', '/predict', b'not a PNG', {'Content-Type': 'image/png'})
            res = conn.getresponse()
            assert res.status == 400
            res.read()
            conn.close()
        finally:
            server.shutdown()
            thread.join(timeout=3)
