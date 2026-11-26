"""Run the five-image transfer check. Never serialize source pixels or raw predictions."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unicodedata
from urllib.parse import quote
from urllib.request import urlopen

import onnxruntime
from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from doclab.model import LayoutPredictor
from doclab.pipeline import run_pipeline


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(path, expected):
    if digest(path) != expected:
        raise ValueError(f"Hash mismatch for {path.name}")


def reference_visible(regions, field, value):
    """Diagnostic only. A repeated value on another line can also count."""
    if field == 'date':
        pattern = r'(?<!\d)' + r'[-./]'.join(value.split('-')) + r'(?!\d)'
    else:
        number = str(value)
        grouped = f'{value:,}'
        pattern = r'(?<![\d,])(?:' + number + '|' + grouped + r')(?![\d,])'
    for region in regions:
        text = unicodedata.normalize('NFKC', region['text'])
        # Only remove spaces next to common numeric separators. Do not join
        # unrelated numbers from different columns into a new number.
        text = re.sub(r'\s*([,./-])\s*', r'\1', text)
        if re.search(pattern, text):
            return True
    return False


def assess(result, field, expected):
    if expected is None:
        return 'unscorable'
    prediction = result['fields']['amount' if field == 'total' else 'date']
    if prediction == str(expected):
        return 'exact'
    prefix = 'abstained' if prediction is None else 'wrong'
    suffix = 'seen' if reference_visible(result['regions'], field, expected) else 'unseen'
    return f'{prefix}_reference_{suffix}'


def main():
    protocol = json.loads((HERE / 'protocol.json').read_text())
    references = json.loads((HERE / 'references.json').read_text())
    if [row['filename'] for row in references] != protocol['filenames']:
        raise ValueError('Reference selection or order changed')
    model = ROOT / 'models/layout.int8.onnx'
    tessdata = Path(os.environ.get('MUNSEO_TESSDATA', ROOT / 'assets/tessdata'))
    verify(model, protocol['model_sha256'])
    verify(tessdata / 'kor.traineddata', protocol['kor_sha256'])
    predictor = LayoutPredictor(protocol['variant'])
    rows = []
    base = f"https://huggingface.co/datasets/{protocol['dataset']}/resolve/{protocol['revision']}"
    with tempfile.TemporaryDirectory(prefix='munseo-external-') as folder:
        for ref in references:
            path = Path(folder) / ref['filename']
            with urlopen(base + '/' + quote(path.name), timeout=45) as response:
                path.write_bytes(response.read())
            verify(path, ref['sha256'])
            with Image.open(path) as image:
                result = run_pipeline(image, protocol['variant'], predictor)
            fields = {name: assess(result, name, ref[name]) for name in ('date', 'total')}
            rows.append(dict(filename=path.name, **fields))
            path.unlink()

    summary = {}
    for field in ('date', 'total'):
        n = sum(row[field] != 'unscorable' for row in rows)
        hits = sum(row[field] == 'exact' for row in rows)
        summary[field] = {'correct': hits, 'denominator': n, 'accuracy': hits / n if n else None}
    report = {
        'variant': protocol['variant'],
        'model_sha256': digest(model),
        'pipeline_source_sha256': digest(ROOT / 'doclab/pipeline.py'),
        'tesseract': subprocess.check_output(['tesseract', '--version'], text=True).splitlines()[0],
        'onnxruntime': onnxruntime.__version__,
        'summary': summary,
        'rows': rows,
    }
    (HERE / 'results.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(summary))


if __name__ == '__main__':
    main()
