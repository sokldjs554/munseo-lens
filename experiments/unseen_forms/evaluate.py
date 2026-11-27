"""Run one frozen, fresh OCR pass and compare or save its canonical predictions."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess

import onnxruntime
from PIL import Image
import torch

from doclab.forms import FormsReader
from doclab.model import LayoutPredictor
from doclab.pipeline import ocr_regions, run_pipeline

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
EXPECTED_PROTOCOL="26d3704b6fd1d42949715fb1cb2e01211d7564f807e3e1c8ffc34885b7bdc1d9"
EXPECTED_INPUT_LOCK="addf939093e0b2383b39ff92435995b107e733a7f0dc48741eb95bee9526e9f8"
EXPECTED_MANIFEST="2b0eb0463a7e735464872ead47ad0ce0263cfe042c44af2cb3780d56f6725813"


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def encode(rows):
    return (json.dumps(rows,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False)+"\n").encode()


def verify():
    if sha(HERE/"protocol.json")!=EXPECTED_PROTOCOL or sha(HERE/"manifest.json")!=EXPECTED_MANIFEST:
        raise ValueError("The preregistered protocol or reference images changed.")
    if sha(HERE/"input-lock.json") != EXPECTED_INPUT_LOCK:
        raise ValueError("Input lock differs from the recorded pre-inference snapshot.")
    protocol=json.loads((HERE/"protocol.json").read_text())
    lock=json.loads((HERE/"input-lock.json").read_text())
    for key,digest in protocol["frozen_sha256"].items():
        if sha(ROOT/key)!=digest:
            raise ValueError(f"Frozen baseline file changed: {key}")
    for key,digest in lock["image_sha256"].items():
        if sha(HERE/"images"/key)!=digest:
            raise ValueError(f"Sealed image changed: {key}")


def reconstruct(doc):
    with Image.open(HERE/doc["image"]) as source:
        image=source.convert("RGB")
    return image,ocr_regions(image)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase",choices=("capture","verify"))
    args=parser.parse_args()
    verify()
    os.environ["MUNSEO_TESSDATA"]=str(ROOT/"assets/tessdata")
    torch.set_num_threads(1)
    docs=json.loads((HERE/"manifest.json").read_text())
    baseline=LayoutPredictor("baseline")
    rules=FormsReader(learned=False)
    current=FormsReader()
    all_outputs=[]
    with ThreadPoolExecutor(max_workers=2) as pool:
        for doc,(image,lines) in zip(docs,pool.map(reconstruct,docs)):
            outputs={"baseline":run_pipeline(image,"baseline",baseline,regions=lines),
                     "rules":rules.predict(image,lines=lines),"current":current.predict(image,lines=lines)}
            all_outputs.append({"id":doc["id"],"outputs":outputs})
    path=HERE/"predictions.json"
    payload=encode(all_outputs)
    if args.phase=="capture":
        path.write_bytes(payload)
        print("Captured",len(all_outputs),"pages",sha(path),flush=True)
    else:
        reference=json.loads(path.read_text())
        by_method={key:sum(a["outputs"][key]==b["outputs"][key] for a,b in zip(reference,all_outputs))
                   for key in all_outputs[0]["outputs"]}
        verification={"repeat_mode":"new Python process, fresh Tesseract for every page",
                      "first_run_sha256":sha(path),"second_run_sha256":hashlib.sha256(payload).hexdigest(),
                      "exact_page_agreement":by_method,"pages":len(all_outputs),
                      "tesseract":subprocess.check_output(["tesseract","--version"],text=True).splitlines()[0],
                      "torch":torch.__version__,"ort":onnxruntime.__version__,"python":platform.python_version(),
                      "protocol_sha256":EXPECTED_PROTOCOL,"input_lock_sha256":sha(HERE/"input-lock.json")}
        if path.read_bytes()!=payload:
            raise ValueError(f"Repeatability mismatch: {verification}")
        (HERE/"replay.json").write_text(json.dumps(verification,indent=2)+"\n")
        print(json.dumps(verification),flush=True)


if __name__=="__main__":
    main()
