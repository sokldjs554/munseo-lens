"""Build two redacted examples and verified safe predictions from frozen inferencers."""
import argparse
from contextlib import contextmanager
from functools import partial
from http.server import ThreadingHTTPServer
from datetime import date
import json
import os
from pathlib import Path
import tempfile
from threading import Thread
from urllib.parse import quote

from PIL import Image, ImageOps
from playwright.sync_api import sync_playwright

from browser_check import ASSETS_HASH, FREEZE_HASH, analyze
from browser_live import QuietHandler
from check import (HERE, ROOT, LayoutPredictor, LearnedKIE, covers_center, load_baseline,
                   predict_all, read_json, score, source_path, verify)


@contextmanager
def archived_live(root):
    freeze = root / 'experiments/browser/photo_frozen.json'
    verify(freeze, FREEZE_HASH)
    for name, expected in json.loads(freeze.read_text())['sha256'].items():
        verify(root / name, expected)
    live = root / 'demo/live'
    verify(live / 'assets.json', ASSETS_HASH)
    for name, expected in json.loads((live / 'assets.json').read_text()).items():
        verify(live / 'vendor' / name, expected['sha256'])
    handler = partial(QuietHandler, directory=live)
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f'http://127.0.0.1:{server.server_port}/'
        finally:
            server.shutdown()
            worker.join()


def safe_prediction(output, field, reference, boxes):
    if field not in ('date', 'amount'):
        raise ValueError('Only date and total can be published')
    raw = output['fields'][field]
    if raw is not None:
        value = str(raw)
        if field == 'amount':
            # Only publish printed, human-reviewed amounts, never an arbitrary
            # number from a noisy OCR field (account, card, order identifier).
            if value != str(reference['total']):
                raise ValueError('Unverified amount requires a separate privacy review')
        elif date.fromisoformat(value).isoformat() != value:
            raise ValueError('Only canonical ISO dates may appear in the examples')
    else:
        value = None
    index = output['evidence'][field]
    line = None if index is None else output['regions'][index]['box']
    return dict(value=value, evidence_box_original=line,
                evidence_covers_reference=None if line is None else covers_center(line, boxes),
                evidence_covers_displayed=None if line is None else covers_center(line, boxes[:1]))


def build_one(path, spec, reference, expected, predictions, destination, protocol):
    name, viewport = spec['filename'], spec['viewport']
    x0, y0, x1, y1 = viewport
    mask = Image.new('RGB', (x1-x0, y1-y0), (17, 22, 27))
    fields = {}
    for key, out in predictions.items():
        if score(out, reference, spec['boxes']) != expected[key]:
            raise ValueError(f'Prediction disagrees with the frozen outcome for {key}')
    with Image.open(path) as image:
        image = ImageOps.exif_transpose(image).convert('RGB')
        for field, boxes in spec['boxes'].items():
            x, y, right, bottom = boxes[0]
            mask.paste(image.crop(boxes[0]), (x-x0, y-y0))
            fields[field] = dict(
                box=[x-x0, y-y0, right-x0, bottom-y0],
                reference=reference['total' if field == 'amount' else field],
                **{key: row[field]['status'] for key, row in expected.items()},
                predictions={key: safe_prediction(out, field, reference, boxes)
                             for key, out in predictions.items()})
    asset = spec['id'] + '.png'
    mask.save(destination / asset)
    source = f"https://huggingface.co/datasets/{protocol['dataset']}/blob/{protocol['revision']}/{quote(name)}"
    return dict(id=spec['id'], image=asset, source_url=source, width=mask.width,
                height=mask.height, source_width=spec['width'], source_height=spec['height'],
                source_viewport=viewport, fields=fields)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chromium', help='Optional path to a Chromium executable')
    parser.add_argument('--frozen-root', required=True, type=Path,
                        help='Prepared v2.0.0 source directory containing the frozen browser code and vendor assets')
    args = parser.parse_args()
    protocol = read_json('protocol.json')
    specs = read_json('evidence_references.json')
    verify(HERE / 'evidence_references.json', protocol['sealed_evidence_sha256'])
    verify(HERE / 'references.json', protocol['sealed_reference_sha256'])
    frozen = read_json('frozen.json')
    for relpath, sha in frozen['files'].items():
        verify(ROOT / relpath, sha)
    os.environ.setdefault('MUNSEO_TESSDATA', str(ROOT / 'assets/tessdata'))
    tessdata = Path(os.environ['MUNSEO_TESSDATA'])
    verify(tessdata / 'kor.traineddata', frozen['tessdata_sha256'])
    verify(tessdata / 'eng.traineddata', frozen['files']['assets/tessdata/eng.traineddata'])
    hashes = read_json('image_hashes.json')
    references = {r['filename']: r for r in read_json('references.json')}
    native_results = {r['filename']: r for r in read_json('results.json')['rows']}
    browser_results = {r['filename']: r for r in read_json('browser_results.json')['rows']}
    destination = ROOT / 'demo/transfer'
    destination.mkdir(exist_ok=True)
    examples = []
    with tempfile.TemporaryDirectory() as temporary, archived_live(args.frozen_root.resolve()) as url, sync_playwright() as pw:
        directory = Path(temporary)
        predictor, ranker = LayoutPredictor('int8'), LearnedKIE()
        baseline = load_baseline(directory)
        browser = pw.chromium.launch(executable_path=args.chromium, args=['--no-sandbox'])
        for spec in specs:
            name = spec['filename']
            path = source_path(name, protocol, directory, None)
            verify(path, hashes[name])
            with Image.open(path) as image:
                predictions = predict_all(image, baseline, predictor, ranker)
            predictions['browser_photo'], _ = analyze(browser, url, path)
            expected = {k: native_results[name][k] for k in ('v1', 'v2', 'learned')}
            expected['browser_photo'] = browser_results[name]['browser_photo']
            examples.append(build_one(path, spec, references[name], expected, predictions,
                                      destination, protocol))
            path.unlink()
        browser.close()
    data = dict(attribution='HumynLabs, Korean Receipts Dataset', license='CC BY 4.0',
                license_url='https://creativecommons.org/licenses/by/4.0/',
                modification='Original photos cropped; all pixels outside two manually reviewed value boxes replaced with a solid color. Inference used complete originals.',
                coordinates='field.box is the displayed human value box relative to the redacted crop. Model evidence_box_original is the selected OCR line on the complete oriented image. evidence_covers_reference accepts any pre-annotated occurrence of the same date or final amount. evidence_covers_displayed checks only the printed occurrence visible in the crop.',
                examples=examples)
    (destination / 'examples.json').write_text(json.dumps(data, indent=2)+'\n')


if __name__ == '__main__':
    main()
