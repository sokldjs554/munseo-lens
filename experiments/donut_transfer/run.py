"""Compare a pinned CORD fine-tune against the existing Korean transfer protocol on CPU."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
from urllib.parse import quote
from urllib.request import urlopen

import torch
import transformers
from PIL import Image, ImageOps
from transformers import DonutProcessor, VisionEncoderDecoderModel

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'transfer'))
from check import read_json, source_path, verify

REVISION = '8003d433113256b4ce3a0f5bf604b29ff78a7451'
MODEL = 'naver-clova-ix/donut-base-finetuned-cord-v2'
AMOUNT = re.compile(r'(?:₩|￦)?\s*(\d+|\d{1,3}(?:,\d{3})+|\d{1,3}(?:\.\d{3})+)\s*원?')


def prepare_weights(directory):
    directory.mkdir(parents=True, exist_ok=True)
    for filename, sha in json.loads((HERE / 'weights.json').read_text()).items():
        path = directory / filename
        if not path.exists():
            url = f'https://huggingface.co/{MODEL}/resolve/{REVISION}/{quote(filename)}?download=true'
            with NamedTemporaryFile(dir=directory, delete=False) as temp:
                temporary = Path(temp.name)
                try:
                    with urlopen(url, timeout=120) as source:
                        shutil.copyfileobj(source, temp, length=2**20)
                    temp.flush()
                    with temporary.open('rb') as downloaded:
                        if hashlib.file_digest(downloaded, 'sha256').hexdigest() != sha:
                            raise ValueError(f'Weight checksum mismatch for {filename}')
                    temporary.replace(path)
                finally:
                    temporary.unlink(missing_ok=True)
        with path.open('rb') as existing:
            if hashlib.file_digest(existing, 'sha256').hexdigest() != sha:
                raise ValueError(f'Unexpected local file: {path}')


def normalized(value):
    match = AMOUNT.fullmatch(value.strip()) if isinstance(value, str) else None
    return int(re.sub(r'[,.]', '', match[1])) if match else None


def predict(image, model, processor, prompt):
    tok = processor.tokenizer
    pixels = processor(ImageOps.exif_transpose(image).convert('RGB'), return_tensors='pt').pixel_values
    with torch.inference_mode():
        seq = model.generate(pixels, decoder_input_ids=prompt, max_length=768, num_beams=1,
                             use_cache=True, do_sample=False, eos_token_id=tok.eos_token_id,
                             pad_token_id=tok.pad_token_id, bad_words_ids=[[tok.unk_token_id]])
    decoded = processor.batch_decode(seq)[0].replace(tok.eos_token, '').replace(tok.pad_token, '')
    tree = processor.token2json(re.sub(r'<.*?>', '', decoded, count=1).strip())
    total = tree.get('total', {}) if isinstance(tree, dict) else {}
    present = isinstance(total, dict) and 'total_price' in total
    return dict(normalized_total=normalized(total['total_price']) if present else None,
                root_type=type(tree).__name__, field_present=present,
                generated_tokens=int(seq.shape[1]))


def aggregate(rows):
    return {key: sum(row['outcome'] == key for row in rows) for key in ('exact', 'wrong', 'missing')}


def report(rows):
    return dict(model=MODEL, revision=REVISION, weights_sha256=json.loads((HERE / 'weights.json').read_text())['pytorch_model.bin'],
                torch=str(torch.__version__), transformers=transformers.__version__, device='cpu', cpu_threads=4,
                batch_size=1, max_length=768, beams=1, prompt='<s_cord-v2>',
                target_path='total.total_price', all_images=aggregate(rows),
                independent=aggregate([row for row in rows if row['independent']]), rows=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model-dir', type=Path, required=True, help='Reusable directory for 806 MB pinned model')
    parser.add_argument('--output', type=Path, default=HERE / 'results.json')
    args = parser.parse_args()
    prepare_weights(args.model_dir)
    protocol, hashes = read_json('protocol.json'), read_json('image_hashes.json')
    verify(HERE.parent / 'transfer/references.json', protocol['sealed_reference_sha256'])
    refs = read_json('references.json')
    if [r['filename'] for r in refs] != protocol['filenames']:
        raise ValueError('Reference set differs from the fixed selection')
    torch.set_num_threads(4)
    model = VisionEncoderDecoderModel.from_pretrained(args.model_dir, local_files_only=True).eval()
    processor = DonutProcessor.from_pretrained(args.model_dir, local_files_only=True)
    prompt = processor.tokenizer('<s_cord-v2>', add_special_tokens=False, return_tensors='pt').input_ids
    rows = []
    with TemporaryDirectory(prefix='cord-transfer-') as temporary:
        for ref in refs:
            path = source_path(ref['filename'], protocol, Path(temporary), None)
            verify(path, hashes[ref['filename']])
            with Image.open(path) as image:
                pred = predict(image, model, processor, prompt)
            path.unlink()
            value = pred['normalized_total']
            status = 'missing' if value is None else 'exact' if value == ref['total'] else 'wrong'
            rows.append(dict(filename=ref['filename'], independent=ref['independent_representative'],
                             outcome=status, **pred))
            print(f'{len(rows)}/{len(refs)} {status}', flush=True)
    args.output.write_text(json.dumps(report(rows), indent=2) + '\n')


if __name__ == '__main__':
    main()
