"""Fine-tune Korean Tesseract LSTM on training crops; select on val, score paired test crops."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import unicodedata
from urllib.request import urlopen

from PIL import Image, ImageOps

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from doclab.metrics import edit_distance

PROTOCOL = json.loads((HERE/'protocol.json').read_text())
os.environ['OMP_THREAD_LIMIT'] = '1'
os.environ['OMP_NUM_THREADS'] = '1'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n')


def command(args, log):
    with log.open('w') as output:
        completed = subprocess.run([str(arg) for arg in args], stdout=output, stderr=subprocess.STDOUT)
    if completed.returncode:
        raise RuntimeError(f'{args[0]} failed, see {log}:\n{log.read_text()[-1500:]}')


def upstream(work):
    base = work/'base'
    base.mkdir(exist_ok=True)
    source = 'https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/'+PROTOCOL['base_revision']+'/'
    for filename, expected in [('kor.traineddata', PROTOCOL['base_sha256']), ('LICENSE', PROTOCOL['license_sha256'])]:
        path = base/filename
        if not path.exists():
            with urlopen(source+filename, timeout=60) as response:
                path.write_bytes(response.read())
        if digest(path) != expected:
            raise ValueError(f'Unexpected {filename}')
    command(['combine_tessdata', '-e', base/'kor.traineddata', base/'kor.lstm'], work/'combine.log')
    return base


def prepare(work):
    path = ROOT/'data/manifest.json'
    if digest(path) != PROTOCOL['manifest_sha256']:
        raise ValueError('Original manifest changed')
    docs = json.loads(path.read_text())
    entries = defaultdict(list)
    for doc in docs:
        for index, region in enumerate(doc['regions']):
            entries[doc['split']].append({'id':f"{doc['id']}-{index:02}", 'doc':doc['id'],
                'image':doc['image'], 'quality':doc['quality'], **region})
    rng = random.Random(PROTOCOL['seed'])
    train = []
    for role in PROTOCOL['roles']:
        pool = [r for r in entries['train'] if r['role']==role]
        rng.shuffle(pool)
        train.extend(pool[:PROTOCOL['train_per_role']])
    rng.shuffle(train)
    entries['train'] = train
    for split, records in entries.items():
        folder = work/split
        folder.mkdir(exist_ok=True)
        for r in records:
            with Image.open(ROOT/r['image']) as page:
                crop = ImageOps.expand(page.convert('L').crop(r['box']), border=6, fill=255)
            img_path = folder/(r['id']+'.png')
            crop.save(img_path)
            if split=='train':
                w,h = crop.size
                img_path.with_suffix('.box').write_text(f"WordStr 0 0 {w} {h} 0 #{r['text']}\n\t 0 0 {w} {h} 0\n")
        (work/(split+'.images')).write_text(''.join(str(folder/(r['id']+'.png'))+'\n' for r in records))
    return entries


def train_models(work, base, rows, config):
    def pack(row):
        path = work/'train'/(row['id']+'.png')
        path.with_suffix('.lstmf').unlink(missing_ok=True)
        command(['tesseract', path, path.with_suffix(''), '--tessdata-dir', base, '-l','kor','--oem','1','--psm','13',config],
                path.with_suffix('.log'))
        lstmf = path.with_suffix('.lstmf')
        if not lstmf.is_file() or not lstmf.stat().st_size:
            raise ValueError(f'Empty training example: {path.name}')
        return lstmf
    with ThreadPoolExecutor(max_workers=3) as executor:
        files = list(executor.map(pack, rows))
    (work/'train.list').write_text(''.join(str(filename)+'\n' for filename in files))
    model = base/'kor.lstm'
    paths = {}
    for halt in PROTOCOL['checkpoints_iterations']:
        # Each candidate starts at the exact upstream parent and sees the same seeded list.
        # Distinct prefixes prevent a previous invocation's auto-resume.
        prefix = work/f'fit-{halt}'/'model'
        prefix.parent.mkdir()
        command(['lstmtraining','--continue_from',model,'--traineddata',base/'kor.traineddata',
                 '--train_listfile',work/'train.list','--model_output',prefix,
                 '--learning_rate',str(PROTOCOL['learning_rate']),'--max_iterations',str(halt),
                 '--max_image_MB','256','--target_error_rate','-1','--debug_interval','0'],
                prefix.parent/'train.log')
        checkpoint = prefix.with_name(prefix.name+'_checkpoint')
        out = prefix.parent/'kor.traineddata'
        command(['lstmtraining','--stop_training','--continue_from',checkpoint,'--traineddata',base/'kor.traineddata',
                 '--model_output',out], prefix.parent/'export.log')
        paths[halt] = out
        print(f'Trained budget {halt}, {out.stat().st_size} bytes',flush=True)
    return paths


def normalize(text):
    return ''.join(unicodedata.normalize('NFC',text).split())


def recognize(work, split, label, model, rows):
    stem = work/f'{split}-{label}'
    # One native Tesseract process per complete split; form feed reliably separates empty lines.
    command(['tesseract', work/(split+'.images'), stem, '--tessdata-dir', model.parent,
             '-l','kor','--oem','1','--psm','7','--dpi','300','-c','page_separator=\f'],
            stem.with_suffix('.log'))
    texts = stem.with_suffix('.txt').read_text().split('\f')
    if len(texts)==len(rows)+1 and not texts[-1].strip():
        texts.pop()
    if len(texts)!=len(rows):
        raise ValueError(f'{label}: expected {len(rows)} texts, got {len(texts)}')
    details=[]
    for r,pred in zip(rows,texts,strict=True):
        target, recognized = normalize(r['text']), normalize(pred)
        details.append({'id':r['id'],'doc':r['doc'],'role':r['role'],'quality':r['quality'],
                        'reference':r['text'],'text':pred.strip(),'chars':len(target),'edits':edit_distance(target,recognized)})
    return details


def summary(rows):
    edits = sum(x['edits'] for x in rows)
    chars = sum(x['chars'] for x in rows)
    return {'lines':len(rows),'chars':chars,'edits':edits,'cer':edits/chars,
            'exact_lines':sum(x['edits']==0 for x in rows)}



def write_log(work, target):
    messages = []
    for halt in PROTOCOL['checkpoints_iterations']:
        folder = work/f'fit-{halt}'
        for phase in ('train', 'export'):
            log = (folder/(phase+'.log')).read_text().replace(str(work), '<WORK>')
            messages.append(f'{phase}, iteration budget {halt}\n{log}')
    (target/'training-log.txt').write_text('\n'.join(messages))

def run(work, config, target):
    if (work/'fit-48').exists() or (work/'fit-120').exists():
        raise ValueError('Choose a fresh work directory to prevent native trainer auto-resume')
    work.mkdir(parents=True,exist_ok=True)
    target.mkdir(parents=True,exist_ok=True)
    base = upstream(work)
    entries = prepare(work)
    trained = train_models(work, base, entries['train'], config)
    candidates = {'base':base/'kor.traineddata', **{str(k):v for k,v in trained.items()}}
    val = {key:summary(recognize(work,'val',key,path,entries['val'])) for key,path in candidates.items()}
    best = str(min(trained,key=lambda k:(val[str(k)]['cer'],k)))
    tests = {key:recognize(work,'test',key,candidates[key],entries['test']) for key in ('base',best)}
    paired = [{**a,'base':a['text'],'base_edits':a['edits'],'tuned':b['text'],'tuned_edits':b['edits']}
              for a,b in zip(tests['base'],tests[best],strict=True)]
    for row in paired:
        del row['text'],row['edits']
    report={'protocol_sha256':digest(HERE/'protocol.json'),'native_versions':{
              name:subprocess.check_output([name,'--version'],text=True,stderr=subprocess.STDOUT).splitlines()[0]
              for name in ('lstmtraining','combine_tessdata','tesseract')},
            'lstm_train_config_sha256':digest(config), 'split':{name:{'documents':len({r['doc'] for r in rows}),
              'lines':len(rows)} for name,rows in entries.items()},'train_ids':[r['id'] for r in entries['train']],
            'train_roles':dict(Counter(r['role'] for r in entries['train'])), 'models':{
              name:{'size_bytes':path.stat().st_size,'sha256':digest(path)} for name,path in candidates.items()},
            'validation':val,'selected_budget':int(best),'test':{k:summary(v) for k,v in tests.items()},
            'quality':{q:{k:summary([r for r in rows if r['quality']==q]) for k,rows in tests.items()}
                       for q in sorted({r['quality'] for r in entries['test']})}}
    write_json(target/'results.json',report)
    write_json(target/'test-lines.json',paired)
    write_log(work, target)
    print(json.dumps({'validation':val,'test':report['test']},indent=2),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--work',type=Path,required=True)
    p.add_argument('--config',type=Path,default=Path('/usr/share/tesseract-ocr/5/tessdata/configs/lstm.train'))
    p.add_argument('--output',type=Path,default=HERE)
    args=p.parse_args()
    run(args.work.resolve(),args.config.resolve(),args.output.resolve())
