"""Exercise browser-only inference over HTTP using actual OCR and ONNX WASM."""
import argparse
import contextlib
import functools
import http.server
import io
import json
import threading
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
from PIL import Image
from playwright.sync_api import expect, sync_playwright

from doclab.model import line_inputs

ROOT = Path(__file__).resolve().parents[1]


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@contextlib.contextmanager
def local_demo(folder=None):
    handler = functools.partial(QuietHandler, directory=folder or ROOT / 'demo')
    with http.server.ThreadingHTTPServer(('127.0.0.1', 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f'http://127.0.0.1:{server.server_port}/live/'
        finally:
            server.shutdown()
            thread.join()


def read_result(page):
    expect(page.locator('#badge')).to_have_text('분석 완료', timeout=120000)
    with page.expect_download() as download:
        page.locator('#save').click()
    return json.loads(Path(download.value.path()).read_text())


def is_case_workbench(page):
    return page.locator("#case-select").count() > 0


def run_example(page, case_id):
    if is_case_workbench(page):
        page.locator("#case-select").select_option(case_id)
        expect(page.locator("#result-origin")).to_contain_text("저장된 분석")
        page.locator("#run-case").click()
    else:
        page.locator("#example").click()


def upload(page, data, mode="form"):
    if is_case_workbench(page):
        page.locator("#upload-open").click()
        page.locator(f'input[value="{mode}"]').check()
    page.locator("#file").set_input_files(data)


def verify(browser, url):
    page = browser.new_page(accept_downloads=True, ignore_https_errors=url.startswith('https:'))
    requests, errors = [], []
    page.context.on('request', lambda r: requests.append((r.method, r.url)))
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(url)
    run_example(page, 'normal-form')
    example = read_result(page)
    assert example['fields'] == {'issuer': '모래서점', 'date': '2024-04-30', 'amount': '53600'}, example
    source = ROOT / 'demo/samples/test-receipt-000.png'
    private_name = 'private-filename-must-stay-local.png'
    upload(page, {'name': private_name, 'mimeType': 'image/png', 'buffer': source.read_bytes()})
    uploaded = read_result(page)
    assert uploaded['source'] == 'browser_local_image' and uploaded['variant'] == 'onnx_fp32'
    assert uploaded['fields'] == {'issuer': None, 'date': '2024-03-05', 'amount': '312700'}
    assert 'missing_issuer' in uploaded['warnings'] and len(uploaded['regions']) == 6
    assert uploaded['regions'][uploaded['evidence']['amount']]['role'] == 'total'
    page.locator('#values button[data-field="amount"]').click()
    expect(page.locator('#boxes .selected')).to_have_attribute('data-line', str(uploaded['evidence']['amount']))

    boxes = [r['box'] for r in uploaded['regions']] + [[1, 1, 3, 3], [0, 0, 440, 550]]
    result = page.evaluate("""async boxes => {
        const {lineInputs} = await import('./pipeline.js');
        const ctx = document.querySelector('#canvas').getContext('2d');
        const {crops,geometry} = lineInputs(ctx.getImageData(0,0,ctx.canvas.width,ctx.canvas.height), boxes.map(box=>({box})));
        return [Array.from(crops),Array.from(geometry)];
    }""", boxes)
    with Image.open(source) as image:
        crops, geometry = line_inputs(image, boxes)
    np.testing.assert_allclose(crops.ravel(), result[0], atol=1e-7, rtol=0)
    np.testing.assert_allclose(geometry.ravel(), result[1], atol=1e-7, rtol=0)
    # Color, upsampling, identity-size and tall crops exercise both Pillow pass orders.
    pixels = np.random.default_rng(23).integers(0, 256, size=(65, 301, 4), dtype=np.uint8)
    pixels[:, :, 3] = 255
    color_boxes = [[0,0,301,65], [100,3,102,9], [25,4,121,28], [2,2,35,65], [20,0,250,7]]
    colored = page.evaluate("""async ([rgba, boxes]) => {
        const {lineInputs} = await import('./pipeline.js');
        const {crops,geometry} = lineInputs({width:301,height:65,data:rgba}, boxes.map(box=>({box})));
        return [Array.from(crops),Array.from(geometry)];
    }""", [pixels.ravel().tolist(), color_boxes])
    for expected, actual in zip(line_inputs(Image.fromarray(pixels), color_boxes), colored):
        np.testing.assert_allclose(expected.ravel(), actual, atol=1e-7, rtol=0)
    parity = page.evaluate("""async regions => {
       const {fieldsFrom} = await import('./pipeline.js');
       return fieldsFrom([...regions,{...regions.at(-1),text:'합계 100,000원'}]);
    }""", uploaded['regions'])
    assert parity['fields']['amount'] is None and 'ambiguous_amount' in parity['warnings']
    for width in (360, 768, 1440):
        page.set_viewport_size({'width': width, 'height': 900})
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.locator('#clear').click()
    expect(page.locator('#preview')).to_be_hidden()
    expect(page.locator('#values')).not_to_contain_text('312,700')
    blank = io.BytesIO()
    Image.new('RGB', (320, 240), 'white').save(blank, format='JPEG')
    upload(page, {'name':'blank.jpg','mimeType':'image/jpeg','buffer':blank.getvalue()})
    empty = read_result(page)
    assert empty['regions'] == [] and 'no_text_detected' in empty['warnings']
    upload(page, {'name':'invalid.png','mimeType':'image/png','buffer':b'damaged'})
    expect(page.locator('#badge')).to_have_text('실행 오류')
    expect(page.locator('#file')).to_be_enabled()
    run_example(page, 'normal-form')
    assert read_result(page)['fields'] == example['fields']
    if not is_case_workbench(page):
        page.locator('input[value="photo"]').check()
        expect(page.locator('#preview')).to_be_hidden()
    run_example(page, 'discount-photo')
    photo = read_result(page)
    assert photo['variant'] == 'receipt_photo_onnx_fp32'
    assert photo['fields'] == {'issuer':'가상문방','date':'2025-03-19','amount':'15000'}
    assert photo['photo']['rotation_ccw'] == 90 and len(photo['photo']['passes']) >= 4
    assert photo['width'] == 1040 and photo['height'] == 770
    # Original-clockwise synthetic receipt: the date and total occupy different vertical
    # bands in upright space, hence different x positions on the displayed landscape image.
    for key,(left,right) in {'date':(720,810),'amount':(235,340)}.items():
        r = photo['regions'][photo['evidence'][key]]
        assert left <= (r['box'][0]+r['box'][2])/2 <= right, (key,r['box'])
        assert r['role'] in ('title','field','item','total')
    page.locator('#values button[data-field="amount"]').click()
    expect(page.locator('#boxes .selected')).to_have_attribute('data-line',str(photo['evidence']['amount']))
    selection = page.evaluate("""async () => {
      const {photoFields}=await import('./photo.js');
      const make=text=>({text,box:[0,0,100,20],confidence:.97});
      return photoFields([[make('소계 18,000원'),make('할인 3,000원'),make('최종결제 15,000원'),
        make('최종결제 32,000원'),make('유효기간 2029-12-30'),make('거래일 2025-03-19')]]);
    }""")
    assert selection['fields']['amount'] is None and 'ambiguous_amount' in selection['warnings']
    assert selection['fields']['date']=='2025-03-19'
    # A typical 7.2-MP phone frame is reduced internally but exported in original coordinates.
    enlarged = io.BytesIO()
    with Image.open(ROOT/'demo/live/receipt-photo-example.jpg') as sample_image:
        sample_image.resize((3120,2310), Image.Resampling.BILINEAR).save(enlarged, format='JPEG', quality=85)
    upload(page, {'name':'synthetic-phone.jpg','mimeType':'image/jpeg','buffer':enlarged.getvalue()}, mode='photo')
    larger = read_result(page)
    assert (larger['width'], larger['height']) == (3120,2310)
    assert larger['fields']['amount']=='15000' and larger['fields']['date']=='2025-03-19'
    money = larger['regions'][larger['evidence']['amount']]['box']
    assert 235 <= (money[0]+money[2])/6 <= 340
    if is_case_workbench(page):
        page.locator('#clear').click()
        expect(page.locator('#preview')).to_be_hidden()
    else:
        page.locator('input[value="form"]').check()
        expect(page.locator('#status')).to_have_text('파일을 선택하면 분석을 시작합니다.')
    assert not errors, errors
    remote_calls = [(method, address) for method, address in requests if urlsplit(address).scheme in ('http','https')]
    assert all(method=='GET' and urlsplit(address).netloc==urlsplit(url).netloc and private_name not in address
               for method,address in remote_calls), remote_calls
    assert not any('results.json' in address for _,address in requests)
    print('Real WASM OCR + FP32 ONNX passed, 2 PNGs, empty JPEG, malformed input, retry,')
    print('missing/ambiguous KIE, linked evidence, JSON, 3 viewports and first-party GETs only.')
    print('Photo mode passed: synthetic 90-degree photo, three fields, discount, ambiguity and original-coordinate evidence.')
    print(f'Python vs JS pixels/geometry matched to 1e-7 for {len(boxes)+len(color_boxes)} grayscale/color boxes.')
    page.close()


def evaluate_corpus(browser, url, path):
    """Compare browser OCR/fields against frozen native predictions and synthetic gold."""
    data = json.loads((ROOT / 'demo/results.json').read_text())
    page = browser.new_page(accept_downloads=True, ignore_https_errors=url.startswith('https:'))
    page.goto(url)
    docs = []
    matched = dict.fromkeys(('fields', 'texts', 'boxes', 'roles', 'evidence', 'warnings'), 0)
    field_correct = {k: 0 for k in ('issuer', 'date', 'amount')}
    field_agree = dict(field_correct)
    for doc in data['documents']:
        name = doc['id']
        upload(page, ROOT / 'demo/samples' / (name + '.png'))
        pred = read_result(page)
        native = doc['runs']['improved']
        agree = {k: pred[k] == native[k] for k in ('fields', 'evidence', 'warnings')}
        for label, key in [('texts','text'), ('boxes','box'), ('roles','role')]:
            agree[label] = [r[key] for r in pred['regions']] == [r[key] for r in native['regions']]
        for key, yes in agree.items():
            matched[key] += int(yes)
        for key in field_correct:
            field_correct[key] += int(pred['fields'][key] == doc['fields'][key])
            field_agree[key] += int(pred['fields'][key] == native['fields'][key])
        docs.append({'id': name, 'fields': pred['fields'], 'native_agreement': agree})
    report = {'browser': browser.version, 'n': len(docs),
              'scope': 'Synthetic Korean receipts and invoices from the frozen 48-page v1 test split. '
                       'Compared with saved native improved (PyTorch FP32) results; the browser uses FP32 ONNX. '
                       'Agreement counts exact matches including abstentions. Field accuracy uses synthetic gold.',
              'document_exact_agreement': matched, 'field_agreement': field_agree,
              'field_correct': field_correct, 'documents': docs}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n')
    print('48-page agreement', matched, field_agree, 'field accuracy counts', field_correct)
    page.close()


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', help='Root of the deployed live route, ending in /')
    parser.add_argument('--chromium', help='Optional path to existing Chromium executable')
    parser.add_argument('--corpus-report', type=Path, help='Evaluate all 48 local samples and save JSON')
    args=parser.parse_args()
    with local_demo() if not args.url else contextlib.nullcontext(args.url) as url:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=args.chromium, args=['--no-sandbox'])
            verify(browser,url)
            if args.corpus_report:
                evaluate_corpus(browser, url, args.corpus_report)
            browser.close()
