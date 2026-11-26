"""Create two CC BY 4.0 crops using only manually approved pixels; use after check.py."""
import json
from pathlib import Path
import tempfile
from urllib.parse import quote

from PIL import Image, ImageOps

from check import HERE, ROOT, read_json, source_path, verify


def main():
    protocol = read_json('protocol.json')
    specs = read_json('evidence_references.json')
    verify(HERE / 'evidence_references.json', protocol['sealed_evidence_sha256'])
    hashes = read_json('image_hashes.json')
    references = {r['filename']: r for r in read_json('references.json')}
    results = {r['filename']: r for r in read_json('results.json')['rows']}
    destination = ROOT / 'demo/transfer'
    destination.mkdir(exist_ok=True)
    examples = []
    with tempfile.TemporaryDirectory() as temporary:
        for spec in specs:
            name, viewport = spec['filename'], spec['viewport']
            path = source_path(name, protocol, Path(temporary), None)
            verify(path, hashes[name])
            x0, y0, x1, y1 = viewport
            mask = Image.new('RGB', (x1-x0, y1-y0), (17, 22, 27))
            fields = {}
            with Image.open(path) as image:
                image = ImageOps.exif_transpose(image).convert('RGB')
                for field, boxes in spec['boxes'].items():
                    x, y, right, bottom = boxes[0]
                    mask.paste(image.crop(boxes[0]), (x-x0, y-y0))
                    fields[field] = dict(
                        box=[x-x0, y-y0, right-x0, bottom-y0],
                        reference=references[name]['total' if field == 'amount' else field],
                        **{k: results[name][k][field]['status'] for k in ('v1','v2','learned')})
            asset = spec['id'] + '.png'
            mask.save(destination / asset)
            source = f"https://huggingface.co/datasets/{protocol['dataset']}/blob/{protocol['revision']}/{quote(name)}"
            examples.append(dict(id=spec['id'], image=asset, source_url=source,
                                 width=mask.width, height=mask.height, source_viewport=viewport,
                                 fields=fields))
    data = dict(attribution='HumynLabs, Korean Receipts Dataset', license='CC BY 4.0',
                license_url='https://creativecommons.org/licenses/by/4.0/',
                modification='Original photos cropped; all pixels outside two manually reviewed value boxes replaced with a solid color. Inference used complete originals.',
                examples=examples)
    (destination / 'examples.json').write_text(json.dumps(data, indent=2)+'\n')


if __name__ == '__main__':
    main()
