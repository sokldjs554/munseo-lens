"""Check only the five known pilot images using the frozen, browser-local pipeline."""
import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'tests'))
sys.path.insert(0,str(ROOT))
from browser_live import local_demo, read_result

HERE = Path(__file__).resolve().parent
DEV_IDS = ('1','10','11','12','13')


def run(executable):
    frozen=json.loads((HERE/'photo_frozen.json').read_text())
    for name,expected in frozen['sha256'].items():
        if hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=expected:
            raise ValueError(f'Frozen file changed: {name}')
    base=ROOT/'experiments/external'
    protocol=json.loads((base/'protocol.json').read_text())
    references=json.loads((base/'references.json').read_text())
    assert tuple(r['filename'].split('_')[-1].split('.')[0] for r in references)==DEV_IDS
    rows=[]
    with tempfile.TemporaryDirectory() as tmp, local_demo() as url, sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=executable,args=['--no-sandbox'])
        for doc_id,ref in zip(DEV_IDS,references,strict=True):
            src=f"https://huggingface.co/datasets/{protocol['dataset']}/resolve/{protocol['revision']}/"+quote(ref['filename'])
            with urlopen(src,timeout=60) as response:
                raw=response.read()
            assert hashlib.sha256(raw).hexdigest()==ref['sha256']
            path=Path(tmp)/ref['filename']
            path.write_bytes(raw)
            page=browser.new_page(accept_downloads=True)
            page.goto(url)
            row={'source_id':doc_id}
            for mode in ('form','photo'):
                page.locator(f'input[value="{mode}"]').check()
                page.locator('#file').set_input_files(path)
                predicted=read_result(page)
                targets={'date':ref['date'],'amount':str(ref['total'])}
                calls=predicted['fields']
                row[mode]={f:('abstained' if calls[f] is None else 'exact' if calls[f]==v else 'wrong')
                           for f,v in targets.items()}
                row[mode]['ocr_ms']=predicted['timing']['ocr_ms']
            rows.append(row)
            print(row,flush=True)
            page.close();path.unlink()
        version=browser.version
        browser.close()
    statuses=('exact','wrong','abstained')
    summary={m:{f:{v:sum(row[m][f]==v for row in rows) for v in statuses} for f in ('date','amount')}
             for m in ('form','photo')}
    report={'scope':'Five previously known development photos. Only statuses and timing are retained. No independent holdout.',
            'browser':version,'reference_sha256':hashlib.sha256((base/'references.json').read_bytes()).hexdigest(),
            'frozen_sha256':hashlib.sha256((HERE/'photo_frozen.json').read_bytes()).hexdigest(),
            'n':len(rows),'rows':rows,'summary':summary}
    (HERE/'photo_development.json').write_text(json.dumps(report,indent=2)+'\n')
    print(summary,flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--chromium',help='Optional Chromium executable path')
    run(p.parse_args().chromium)
