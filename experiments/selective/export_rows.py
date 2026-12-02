"""Write a spreadsheet-friendly ledger of first-pass decisions for each test slot."""
import argparse
import csv
import gzip
import json
from pathlib import Path

from experiments.selective.evaluate import ARMS, CORPUS, FIELDS, verify


def export(results, out):
    verify(results)
    refs = {p['id']:p for p in json.loads((CORPUS / 'test.json').read_bytes())}
    by_page = {}
    with gzip.open(results / 'predictions.jsonl.gz', 'rt', encoding='utf8') as f:
        for line in f:
            sample = json.loads(line)
            if sample['repeat'] == 1:
                by_page.setdefault(sample['id'], {})[sample['arm']] = sample['prediction']
    headings = ['page','transaction','family','quality','field','gold']
    for arm in ARMS:
        headings.extend(f'{arm}_{k}' for k in ('value','state','reason','evidence_text','evidence_xyxy'))
    headings.extend(('selective_gate','selective_crop_ocr_calls'))
    with out.open('w',newline='',encoding='utf-8-sig') as f:
        writer = csv.writer(f)
        writer.writerow(headings)
        for page, ref in refs.items():
            outputs = by_page[page]
            for field in FIELDS:
                gold = ref['fields'][field]
                cells = [page,ref['document'],ref['family'],ref['quality'],field,gold]
                for arm in ARMS:
                    record = outputs[arm]
                    value = record['fields'][field]
                    index = record['evidence'][field]
                    region = record['regions'][index] if index is not None else {}
                    state = ('exact' if value == gold else 'wrong') if value is not None else (
                        'appropriate_null' if gold is None else 'held')
                    cells.extend([value,state,record['audit']['fields'][field]['reason'],
                                  region.get('text'),json.dumps(region['box']) if region else ''])
                trace = outputs['selective']['audit']
                writer.writerow(cells + [trace['reason'],trace['crop_ocr_calls']])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('results', type=Path)
    parser.add_argument('output_csv', type=Path)
    args = parser.parse_args()
    export(args.results,args.output_csv)
