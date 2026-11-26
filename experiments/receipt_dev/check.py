"""Ablate the photo pipeline on the five public development receipts only."""
import hashlib
import json
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from doclab.model import LayoutPredictor
from doclab.pipeline import _prepare_image, ocr_regions, run_pipeline
from doclab.receipt import extract_receipt, receipt_passes

STAGES = ('v1', 'photo_parser_on_v1_ocr', 'paper_crop_one_pass', 'four_passes', 'receipt')
DEV_IDS = ('1', '10', '11', '12', '13')


def assess(fields, ref):
    target = {'date': ref['date'], 'amount': str(ref['total'])}
    return {field: 'abstained' if fields[field] is None else
            ('exact' if fields[field] == truth else 'wrong') for field, truth in target.items()}


def evaluate(path, ref, predictor):
    with Image.open(path) as original:
        image = _prepare_image(original)
    old_ocr = ocr_regions(image, 'int8')
    passes = receipt_passes(image)
    fields = [
        run_pipeline(image, 'int8', predictor=predictor, regions=old_ocr)['fields'],
        extract_receipt([old_ocr])[0],
        extract_receipt(passes[:1])[0],
        extract_receipt(passes[:4])[0],
        extract_receipt(passes)[0],
    ]
    return {stage: assess(prediction, ref) for stage, prediction in zip(STAGES, fields, strict=True)}


def main():
    ref_path = ROOT / 'experiments/external/references.json'
    protocol = json.loads((ref_path.parent / 'protocol.json').read_text())
    refs = json.loads(ref_path.read_text())
    ids = [r['filename'].split('_')[-1].split('.')[0] for r in refs]
    if tuple(ids) != DEV_IDS:
        raise ValueError('Development set changed.')
    base = f"https://huggingface.co/datasets/{protocol['dataset']}/resolve/{protocol['revision']}/"
    rows = []
    predictor = LayoutPredictor('int8')
    with tempfile.TemporaryDirectory(prefix='receipt-dev-') as folder:
        for ref, sample_id in zip(refs, DEV_IDS, strict=True):
            path = Path(folder) / ref['filename']
            with urlopen(base + quote(path.name), timeout=60) as response:
                path.write_bytes(response.read())
            if hashlib.sha256(path.read_bytes()).hexdigest() != ref['sha256']:
                raise ValueError(f'Source hash differs for {sample_id}.')
            rows.append(dict(id=sample_id, stages=evaluate(path, ref, predictor)))
            path.unlink()
    summary = {}
    for stage in STAGES:
        summary[stage] = {}
        for field in ('date', 'amount'):
            summary[stage][field] = {status: sum(r['stages'][stage][field] == status for r in rows)
                                     for status in ('exact', 'wrong', 'abstained')}
    report = dict(set='development', n=len(rows), rows=rows, summary=summary,
                  receipt_source_sha256=hashlib.sha256((ROOT/'doclab/receipt.py').read_bytes()).hexdigest())
    (HERE/'results.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
