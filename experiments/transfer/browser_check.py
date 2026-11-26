"""Score the frozen browser photo mode using the original transfer group definitions."""
import argparse
import json
from pathlib import Path
from statistics import median
import sys
import tempfile
from time import perf_counter

from playwright.sync_api import expect, sync_playwright

from check import HERE, ROOT, read_json, score, source_path, summarize, verify
sys.path.insert(0, str(ROOT / 'tests'))
from browser_live import local_demo

FREEZE = ROOT / 'experiments/browser/photo_frozen.json'
FREEZE_HASH = 'fc8f55e34b7caea91c2af53fa6daed9876aa461e1f2fe285f5043d6c18698401'
ASSETS_HASH = '9c632ebb2301aa932c96dd13aeea7dea2d6483229df880e6c7a6ca813946ef8f'


def check_assets():
    verify(FREEZE, FREEZE_HASH)
    for name, expected in json.loads(FREEZE.read_text())['sha256'].items():
        verify(ROOT / name, expected)
    live = ROOT / 'demo/live'
    verify(live / 'assets.json', ASSETS_HASH)
    for name, asset in json.loads((live / 'assets.json').read_text()).items():
        verify(live / 'vendor' / name, asset['sha256'])


def analyze(browser, url, path):
    # A fresh ephemeral page context per image. Capture an in-memory projection
    # of the normal JSON export without downloading its raw text or issuer.
    page = browser.new_page(accept_downloads=False)
    try:
        page.goto(url)
        page.locator('input[value="photo"]').check()
        start = perf_counter()
        page.locator('#file').set_input_files(path)
        expect(page.locator('#badge')).to_have_text('분석 완료', timeout=250000)
        expect(page.locator('#save')).to_be_enabled()
        wall_ms = round((perf_counter() - start) * 1000)
        result = page.evaluate("""async () => {
            let url;
            const click = HTMLAnchorElement.prototype.click;
            try {
                HTMLAnchorElement.prototype.click = function() { url = this.href };
                document.querySelector('#save').click();
            } finally {
                HTMLAnchorElement.prototype.click = click;
            }
            const data = await (await fetch(url)).json();
            const {date, amount} = data.fields;
            return {
                variant: data.variant, fields: {date, amount}, evidence: data.evidence,
                regions: data.regions.map(r => ({box: r.box})), timing: data.timing
            };
        }""")
        if result['variant'] != 'receipt_photo_onnx_fp32':
            raise RuntimeError('Browser did not execute receipt-photo inference.')
        return result, {'file_to_ready_ms': wall_ms, **result['timing']}
    finally:
        page.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chromium', help='Optional Chromium executable path')
    args = parser.parse_args()
    check_assets()
    protocol = read_json('protocol.json')
    verify(HERE / 'references.json', protocol['sealed_reference_sha256'])
    verify(HERE / 'evidence_references.json', protocol['sealed_evidence_sha256'])
    hashes = read_json('image_hashes.json')
    refs = read_json('references.json')
    if [r['filename'] for r in refs] != protocol['filenames']:
        raise ValueError('Holdout references disagree with prespecified file selection.')
    marked = {r['filename']: r['boxes'] for r in read_json('evidence_references.json')}
    rows = []
    with tempfile.TemporaryDirectory(prefix='munseo-browser-transfer-') as folder, local_demo() as url:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=args.chromium, args=['--no-sandbox'])
            version = browser.version
            for ref in refs:
                name = ref['filename']
                path = source_path(name, protocol, Path(folder), None)
                verify(path, hashes[name])
                output, timing = analyze(browser, url, path)
                row = {k: ref[k] for k in ('filename', 'group', 'independent_representative')}
                row['browser_photo'] = score(output, ref, marked.get(name))
                row['timing'] = timing
                rows.append(row)
                path.unlink()
                print(f'{len(rows)}/{len(refs)}', flush=True)
            browser.close()
    independent = [r for r in rows if r['independent_representative']]
    report = {
        'runtime': 'Headless Chromium, Tesseract.js + ONNX Runtime Web FP32, local static HTTP site',
        'browser': version,
        'photo_frozen_sha256': FREEZE_HASH, 'vendor_manifest_sha256': ASSETS_HASH,
        'reference_sha256': protocol['sealed_reference_sha256'],
        'scope': 'External holdout on frozen browser code; native holdout results were already available. '
                 'New browser context for each image; timings include local asset loading but exclude remote '
                 'source JPEG download. Browser predictions were never used to modify the frozen code.',
        'all_images': summarize(rows, ('browser_photo',)),
        'independent': summarize(independent, ('browser_photo',)),
        'timing': {k: {'median_ms': median(r['timing'][k] for r in rows),
                       'min_ms': min(r['timing'][k] for r in rows),
                       'max_ms': max(r['timing'][k] for r in rows), 'images': len(rows)}
                   for k in rows[0]['timing']},
        'rows': rows,
    }
    (HERE / 'browser_results.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({k: report[k] for k in ('independent', 'all_images', 'timing')},indent=2))


if __name__ == '__main__':
    main()
