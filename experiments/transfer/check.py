"""Evaluate locked extractors on the receipt holdout. Output contains no raw OCR."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.parse import quote
from urllib.request import urlopen

from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from doclab.model import LayoutPredictor
from doclab.learned_kie import LearnedKIE
from doclab.pipeline import run_pipeline

V1_PIPELINE_SHA256 = '7bb74261052e52c1d23f64c7a45f2efa27d233a90476a3f10c66958a6778e575'
V1_WEIGHTS_SHA256 = '43b12c0eb7efafa7eb20005572fc1a1fa61cf2ed1ccbdc9c8dec923a140b03dd'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(path, expected):
    if digest(path) != expected:
        raise ValueError(f'File differs from locked SHA256: {path.name}')


def read_json(name):
    return json.loads((HERE / name).read_text())


def load_baseline(folder):
    path = folder / 'v1_pipeline.py'
    # Reconstruct the archived generic pipeline exactly, including in source ZIPs.
    path.write_bytes((ROOT / 'doclab/pipeline.py').read_bytes())
    subprocess.run(['git', 'apply', '--unidiff-zero', '--no-index', str(HERE / 'restore_v1.patch')],
                   cwd=folder, check=True)
    verify(path, V1_PIPELINE_SHA256)
    spec = importlib.util.spec_from_file_location('transfer_baseline', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def covers_center(evidence_box, reference_boxes):
    left, top, right, bottom = evidence_box
    return any(left <= (x0+x1)/2 < right and top <= (y0+y1)/2 < bottom
               for x0, y0, x1, y1 in reference_boxes)


def predict_all(image, baseline, predictor, ranker):
    v1 = baseline.run_pipeline(image, 'int8', predictor)
    learned = ranker.extract(v1['regions'], v1['width'], v1['height'])
    # Expose the region indices needed by the common scoring function.
    learned['regions'] = v1['regions']
    learned['evidence'] = {key: None if value is None else value['region']
                           for key, value in learned['evidence'].items()}
    v2 = run_pipeline(image, 'receipt', predictor)
    return {'v1': v1, 'v2': v2, 'learned': learned}


def score(result, reference, boxes):
    fields = {}
    for name in ('date', 'amount'):
        target = reference['date' if name == 'date' else 'total']
        pred = result['fields'][name]
        if target is None:
            status = 'unscorable'
        elif pred is None:
            status = 'abstained'
        else:
            status = 'exact' if str(pred) == str(target) else 'wrong'
        entry = {'status': status}
        if boxes:
            region_id = result['evidence'][name]
            hit = (region_id is not None and
                   covers_center(result['regions'][region_id]['box'], boxes[name]))
            entry['exact_and_localized'] = bool(hit and status == 'exact')
        fields[name] = entry
    return fields


def summarize(rows, methods):
    report = {}
    for method in methods:
        stats = {}
        for name in ('date', 'amount'):
            entries = [row[method][name] for row in rows]
            counts = {s: sum(e['status'] == s for e in entries)
                      for s in ('exact', 'wrong', 'abstained', 'unscorable')}
            denominator = len(entries) - counts['unscorable']
            stats[name] = dict(**counts, denominator=denominator,
                               accuracy=counts['exact']/denominator if denominator else None)
        stats['both_exact'] = {
            'correct': sum(all(row[method][name]['status'] == 'exact' for name in ('date', 'amount'))
                           for row in rows),
            'denominator': sum(all(row[method][name]['status'] != 'unscorable' for name in ('date','amount'))
                               for row in rows),
        }
        entries = [e for row in rows for e in row[method].values() if 'exact_and_localized' in e]
        stats['exact_and_localized'] = {
            'correct': sum(e['exact_and_localized'] for e in entries), 'denominator': len(entries)}
        report[method] = stats
    return report


def source_path(name, protocol, directory, private_inputs):
    if private_inputs:
        return private_inputs / name
    path = directory / name
    url = f"https://huggingface.co/datasets/{protocol['dataset']}/resolve/{protocol['revision']}/{quote(name)}"
    with urlopen(url, timeout=60) as response:
        path.write_bytes(response.read())
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--images', type=Path, help='Optional private directory of pinned upstream JPEGs.')
    args = parser.parse_args()
    protocol = read_json('protocol.json')
    verify(HERE / 'references.json', protocol['sealed_reference_sha256'])
    verify(HERE / 'evidence_references.json', protocol['sealed_evidence_sha256'])
    verify(ROOT / 'models/layout.int8.onnx', V1_WEIGHTS_SHA256)
    frozen = read_json('frozen.json')
    for relpath, sha in frozen['files'].items():
        verify(ROOT / relpath, sha)
    references = read_json('references.json')
    annotated = {x['filename']: x['boxes'] for x in read_json('evidence_references.json')}
    hashes = read_json('image_hashes.json')
    if [r['filename'] for r in references] != protocol['filenames']:
        raise ValueError('Holdout order differs from the selection rule')

    os.environ.setdefault('MUNSEO_TESSDATA', str(ROOT / 'assets/tessdata'))
    tessdata = Path(os.environ['MUNSEO_TESSDATA'])
    verify(tessdata / 'kor.traineddata', frozen['tessdata_sha256'])
    verify(tessdata / 'eng.traineddata', frozen['files']['assets/tessdata/eng.traineddata'])
    predictor = LayoutPredictor('int8')
    ranker = LearnedKIE()
    methods = ('v1', 'v2', 'learned')
    rows = []
    with tempfile.TemporaryDirectory(prefix='munseo-holdout-') as folder:
        directory = Path(folder)
        baseline = load_baseline(directory)
        for reference in references:
            name = reference['filename']
            path = source_path(name, protocol, directory, args.images)
            verify(path, hashes[name])
            row = {k: reference[k] for k in ('filename', 'group', 'independent_representative')}
            with Image.open(path) as image:
                for key, result in predict_all(image, baseline, predictor, ranker).items():
                    row[key] = score(result, reference, annotated.get(name))
            rows.append(row)
            if not args.images:
                path.unlink()
    independent = [row for row in rows if row['independent_representative']]
    report = dict(all_images=summarize(rows, methods), independent=summarize(independent, methods), rows=rows)
    (HERE / 'results.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps(report['independent'], indent=2))


if __name__ == '__main__':
    main()
