from PIL import Image

from doclab.pipeline import run_pipeline
from doclab.receipt import _adjacent_totals, _join_rows, extract_receipt


def line(text, x=0, y=0, w=80):
    return dict(text=text, box=[x, y, x+w, y+18], confidence=.9, ocr_pass='test')


def test_discount_net_and_evidence():
    rows = [line('합계 18,000원'), line('행사 할인 -2,000원'), line('카드 결제액 16,000원'),
            line('받은돈 20,000원'), line('거스름돈 4,000원')]
    fields,evidence,_,shown = extract_receipt([rows])
    assert fields['amount'] == '16000'
    assert shown[evidence['amount']]['text'] == '카드 결제액 16,000원'


def test_conflict_date_and_expiry():
    rows = [line('구매 2023-02-29 11:04'), line('유효기간 2029-03-01'), line('합계 10,000'),line('합계 11,000')]
    fields,evidence,warnings,_ = extract_receipt([rows])
    assert fields['date'] is None and evidence['amount'] is None
    assert 'ambiguous_amount' in warnings
    rows.append(line('거래일 24.02.29 13:11'))
    assert extract_receipt([rows])[0]['date'] == '2024-02-29'


def test_sparse_row_and_adjacent_evidence():
    sparse = _join_rows([line('합 계'),line('5,900원',x=180,y=2)])
    result = extract_receipt([sparse])
    assert result[0]['amount']=='5900' and result[3][result[1]['amount']]['box']==[0,0,260,20]
    joined = _adjacent_totals([line('결제금액',y=2),line('4,400',y=23)],0)
    assert extract_receipt([joined])[0]['amount']=='4400'
    far = _adjacent_totals([line('결제금액'),line('2,300',y=260)],0)
    assert extract_receipt([far])[0]['amount'] is None


def test_standalone_prices_malformed_grouping_and_card_numbers():
    for text in ['12,900', '상품 2개 32,100', '부가세 합계 14,000', '결제액 12.00 1', '카드결제 번호 12345678',
                 '합계 9,000 18,000', '합계 -3,000', '합계 0067890']:
        assert extract_receipt([[line(text)]])[0]['amount'] is None, text


def test_blank_and_coordinate_rotation(monkeypatch):
    blank=Image.new('RGB',(120,100),'white')
    assert 'no_text_detected' in run_pipeline(blank,'receipt')['warnings']
    from doclab import receipt
    monkeypatch.setattr(receipt,'_tesseract',lambda patch,psm,lang:[dict(text='내용',box=[0,0,patch.width,patch.height],confidence=.9)])
    for angle in [0,90,180,270]:
        r=receipt._read(blank.convert('L'),angle,(11,13,131,113),'raw',6,'kor')[0]
        assert r['box']==[11,13,131,113]


def test_amount_conflict_resolved_by_repeated_independent_passes():
    f,e,w,s=extract_receipt([[line('합계 42,000')],[line('합계 42,000')],[line('합계 12,000')]])
    assert f['amount']=='42000' and e['amount']==0 and 'competing_amount' in w


def test_camera_mpo_primary_frame_over_http():
    import io
    import json
    import threading
    from http.client import HTTPConnection
    from doclab.service import Handler, LocalServer
    primary = Image.new('RGB',(80,100),'white')
    aux = Image.new('RGB',(80,100),'black')
    payload = io.BytesIO()
    primary.save(payload,format='MPO',save_all=True,append_images=[aux])
    with LocalServer(('127.0.0.1',0),Handler) as server:
        thread = threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            conn = HTTPConnection('127.0.0.1',server.server_port,timeout=10)
            conn.request('POST','/predict?variant=receipt',payload.getvalue(),{'Content-Type':'image/jpeg'})
            response=conn.getresponse()
            assert response.status==200
            assert 'no_text_detected' in json.loads(response.read())['warnings']
            conn.close()
        finally:
            server.shutdown()
            thread.join(timeout=3)
