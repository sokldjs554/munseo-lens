"""Evaluate the locked systems on every final page and build the offline reviewer data."""
import json
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image
import torch
from doclab.metrics import FIELDS, counts, summarize
from doclab.model import LayoutPredictor
from doclab.pipeline import ocr_regions, run_pipeline

ROOT = Path(__file__).resolve().parent
VARIANTS = ("baseline", "improved", "onnx", "int8")


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def main():
    torch.set_num_threads(1)
    records = json.loads((ROOT / "data/manifest.json").read_text())
    tests = [page for page in records if page["split"] == "test"]
    predictors = {v: LayoutPredictor(v) for v in VARIANTS}
    totals = defaultdict(lambda: defaultdict(Counter))
    docs, raw, failures = [], [], []
    output = ROOT / "demo/samples"
    output.mkdir(parents=True, exist_ok=True)
    for page in tests:
        with Image.open(ROOT / page["image"]) as image:
            lines = ocr_regions(image, "improved")
            runs = {v: run_pipeline(image, v, predictor=predictors[v], regions=lines) for v in VARIANTS}
        per_doc = {}
        for v, result in runs.items():
            score = counts(page, result)
            per_doc[v] = dict(score)
            for group in ("overall", *[f"{k}/{page[k]}" for k in ("family","quality","template")],
                          f"family_quality/{page['family']}/{page['quality']}"):
                totals[group][v].update(score)
        wrong = {v: [k for k in FIELDS if page["fields"][k] != result["fields"].get(k)] for v, result in runs.items()}
        if any(wrong.values()) or per_doc["improved"]["fp"] or per_doc["improved"]["fn"] or per_doc["improved"]["edits"]:
            failures.append({"id":page["id"],"family":page["family"],"quality":page["quality"],
                             "wrong_fields":wrong,"improved_counts":per_doc["improved"]})
        raw.append({"id":page["id"],"runs":runs,"counts":per_doc})
        image_path = Path(page["image"])
        shutil.copyfile(ROOT / image_path, output / image_path.name)
        docs.append({**{k:page[k] for k in ("id","family","template","quality","width","height","fields")},
                     "image":"samples/"+image_path.name,"runs":{v:runs[v] for v in ("baseline","improved","int8")}})
    report = {g:{v:summarize(c) for v,c in results.items()} for g,results in totals.items()}
    save(ROOT / "experiments/predictions.json",raw)
    save(ROOT / "experiments/metrics.json",report)
    save(ROOT / "experiments/failures.json",failures)
    save(ROOT / "demo/results.json", {"metrics":report["overall"],"documents":docs})
    for v,scores in report["overall"].items():
        print(v, {k: round(scores[k],4) for k in ("cer","layout_f1","kie_em")})


if __name__ == "__main__":
    main()
