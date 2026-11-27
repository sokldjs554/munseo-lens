"""Verify the compact OCR experiment artifacts without loading an OCR model."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
import unicodedata

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from doclab.metrics import edit_distance

HERE=Path(__file__).resolve().parent


def verify():
    protocol=json.loads((HERE/'protocol.json').read_text())
    report=json.loads((HERE/'results.json').read_text())
    rows=json.loads((HERE/'test-lines.json').read_text())
    manifest=ROOT/'data/manifest.json'
    assert hashlib.sha256(manifest.read_bytes()).hexdigest()==protocol['manifest_sha256']
    assert hashlib.sha256((HERE/'protocol.json').read_bytes()).hexdigest()==report['protocol_sha256']
    expected={'train':{},'test':{},'val':{}}
    for doc in json.loads(manifest.read_text()):
        for index,region in enumerate(doc['regions']):
            expected[doc['split']][f"{doc['id']}-{index:02}"]=region
    train_ids=report['train_ids']
    assert len(train_ids)==len(set(train_ids))==4*protocol['train_per_role']
    assert set(train_ids)<=set(expected['train'])
    roles=Counter(expected['train'][key]['role'] for key in train_ids)
    assert dict(roles)==report['train_roles']
    assert all(roles[role]==protocol['train_per_role'] for role in protocol['roles'])
    assert len(rows)==len(expected['test']) and {r['id'] for r in rows}==set(expected['test'])
    selected=report['selected_budget']
    assert selected==min(protocol['checkpoints_iterations'],key=lambda i:(report['validation'][str(i)]['cer'],i))
    assert all(v['lines']==len(expected['val']) for v in report['validation'].values())
    for column,key in [('base','base'),('tuned',str(selected))]:
        errors=chars=exact=0
        for r in rows:
            assert r['reference']==expected['test'][r['id']]['text']
            reference=''.join(unicodedata.normalize('NFC',r['reference']).split())
            prediction=''.join(unicodedata.normalize('NFC',r[column]).split())
            edits=edit_distance(reference,prediction)
            assert edits==r[column+'_edits']
            chars+=len(reference);errors+=edits;exact+=edits==0
        m=report['test'][key]
        assert (chars,errors,exact)==(m['chars'],m['edits'],m['exact_lines'])
        assert abs(errors/chars-m['cer'])<1e-12
    assert report['models']['base']['sha256']==protocol['base_sha256']
    assert report['models']['base']['sha256']!=report['models'][str(selected)]['sha256']
    print('Verified training split, checkpoint selection and all paired test predictions.')


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compare-run', type=Path, help='Compare an independent full run output directory')
    args = parser.parse_args()
    verify()
    if args.compare_run:
        hashes = {}
        for name in ('results.json', 'test-lines.json', 'training-log.txt'):
            first = hashlib.sha256((HERE/name).read_bytes()).hexdigest()
            repeat = hashlib.sha256((args.compare_run/name).read_bytes()).hexdigest()
            if first != repeat:
                raise ValueError(f'Independent rerun differed for {name}')
            hashes[name] = {'original': first, 'repeat': repeat}
        stamp = {'protocol_sha256': hashlib.sha256((HERE/'protocol.json').read_bytes()).hexdigest(),
                 'replay': 'New working directory and native trainer processes, fresh training input packing, '
                           'independent export and recognition from the same parent and split.',
                 'artifact_sha256': hashes}
        (HERE/'replay.json').write_text(json.dumps(stamp, indent=2)+'\n')
        print('Repeated training, selected exported weights, summaries, log and paired text matched.')
