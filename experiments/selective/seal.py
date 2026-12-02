"""Seal the exact code, assets and document bytes before a new holdout evaluation."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
STUDY = ROOT / 'experiments/selective'
BASE = "512ef31c768cdb50e27048acbd967d87d3c9fc4c"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def seal():
    lock = STUDY / 'freeze.json'
    if lock.exists():
        raise SystemExit("freeze.json already exists. Reproduce with evaluate verify.")
    # The inference path, base OCR weights, three-arm evaluation, masks and PNGs all
    # belong to this snapshot. Blind inputs are hashed without displaying their labels.
    paths = [
        'experiments/selective', 'experiments/columns/infer.py',
        'doclab/forms.py', 'doclab/model.py', 'doclab/pipeline.py', 'doclab/learned_kie.py',
        'models/layout.onnx', 'models/kie_ranker.onnx', 'models/kie_config.json',
        'assets/tessdata/kor.traineddata', 'tests/test_selective*.py',
    ]
    required = ['policy.py','corpus/test.json','evaluate.py','protocol.md']
    if any(not (STUDY / f).is_file() for f in required):
        raise SystemExit("Waiting for the complete policy, data and evaluation code.")
    if git("status", "--porcelain", "--", *paths):
        raise SystemExit("Commit study files before sealing.")
    files = git("ls-files", "-z", "--", *paths).decode().split('\0')
    files = {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
             for name in files if name}
    def version(file):
        return git("log", "-1", "--format=%H", "--", f"experiments/selective/{file}").decode().strip()
    subprocess.run(["git","merge-base","--is-ancestor",BASE,"HEAD"],cwd=ROOT,check=True)
    payload = {"base_commit":BASE, "policy_commit":version('policy.py'),
               "corpus_commit":version('corpus/test.json'), "evaluator_commit":version('evaluate.py'),
               "pre_evaluation_head":git("rev-parse","HEAD").decode().strip(), "files":files}
    with lock.open('x',encoding='utf8') as out:
        json.dump(payload,out,indent=2,sort_keys=True)
        out.write('\n')
    print(f"Sealed {len(files)} files. Commit freeze.json before starting evaluation.")


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    seal()
