"""Refit the released candidate ranker with additional two-column training pages.

Run from the repository root with python -m experiments.columns.fit.
"""
import argparse
import hashlib
import json
import platform
import subprocess
import tempfile
from pathlib import Path

import onnx
import onnxruntime as ort
import torch
from onnxruntime.quantization import QuantType, quantize_dynamic

from doclab.learned_kie import DIM
from doclab.learned_kie_data import augment, prepare
from doclab.model import ROOT
from train_learned_kie import SEED, STEPS, digest, encode, fit, save

OUT = Path(__file__).resolve().parent
WEIGHTS = OUT / "weights" / "augmented"


def existing_data(cache):
    records = [row for row in json.loads((ROOT / "data/manifest.json").read_text())
               if row["split"] in {"train", "val"}]
    train = [row for row in records if row["split"] == "train"]
    by_id = {row["id"]: row for row in records}
    ocr = prepare(records, cache)
    transcript = [encode(row) for row in train]
    observed = [encode(row, by_id[row["id"]]["regions"]) for row in ocr if row["split"] == "train"]
    perturbed = [encode(augment(row, view)) for row in train for view in range(4)]
    val = [encode(row, by_id[row["id"]]["regions"]) for row in ocr if row["split"] == "val"]
    return transcript + observed + perturbed, val


def column_pages(split, cache_dir):
    from experiments.columns.data import CORPUS, load_split

    if split not in {"train", "val"}:
        raise ValueError("Fitting and quantization diagnostics accept train/val only.")
    refs = load_split(split)
    if not refs or any(row["split"] != split for row in refs):
        raise ValueError(f"Invalid {split} manifest.")
    # ocr_page resolves image paths from the repository root.
    refs = [{**row, "image": (CORPUS / row["image"]).relative_to(ROOT).as_posix()} for row in refs]
    by_id = {row["id"]: row for row in refs}
    if len(by_id) != len(refs):
        raise ValueError(f"Duplicate image IDs in {split}.")
    inputs = {
        "records": refs,
        "pixels": [digest(ROOT / row["image"]) for row in refs],
        "ocr_assets": {path: digest(ROOT / path) for path in (
            "assets/tessdata/kor.traineddata", "models/layout.onnx", "doclab/pipeline.py",
            "doclab/learned_kie_data.py", "doclab/model.py")},
        "tesseract": subprocess.check_output(["tesseract", "--version"], text=True).splitlines()[0],
    }
    key = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
    cache = cache_dir / f"columns-{split}-{key}.json"
    ocr = prepare(refs, cache)
    observed = [encode(row, by_id[row["id"]]["regions"]) for row in ocr]
    return refs, observed, digest(cache)


def verify_control(model, thresholds, history):
    released = torch.load(ROOT / "models/kie_ranker.pt", map_location="cpu", weights_only=True)
    released_thresholds = json.loads((ROOT / "models/kie_config.json").read_text())["thresholds"]
    released_fit = json.loads((ROOT / "experiments/learned_kie/freeze.json").read_text())
    state = model.state_dict()
    identical = state.keys() == released.keys() and all(torch.equal(state[k], released[k]) for k in state)
    if not identical or thresholds != released_thresholds:
        raise RuntimeError("Original-data refit did not reproduce the released tensors and thresholds.")
    return {"state_dict_bitwise_equal": identical, "thresholds_equal": True,
            "validation_history_equal": history["validation_history"] ==
                released_fit["training"]["neural_augmented"]["validation_history"]}


def export(model, thresholds, folder):
    folder.mkdir(parents=True, exist_ok=True)
    torch.save(model.state_dict(), folder / "kie_ranker.pt")
    fp32 = folder / "kie_ranker.onnx"
    int8 = folder / "kie_ranker.int8.onnx"
    torch.onnx.export(model, (torch.zeros(2, DIM),), str(fp32), input_names=["features"],
                      output_names=["logits"], dynamic_axes={"features": {0: "candidates"},
                      "logits": {0: "candidates"}}, opset_version=17, dynamo=False)
    onnx.checker.check_model(str(fp32))
    quantize_dynamic(fp32, int8, weight_type=QuantType.QInt8)
    onnx.checker.check_model(str(int8))
    config = json.loads((ROOT / "models/kie_config.json").read_text())
    save(folder / "kie_config.json", {**config, "thresholds": thresholds})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", type=Path, help="Reusable scratch storage for train/val OCR.")
    parser.add_argument("--legacy-ocr-cache", type=Path, help="Existing train_learned_kie.py train/val cache.")
    args = parser.parse_args()
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    with tempfile.TemporaryDirectory() as temp:
        cache_dir = args.cache_dir or Path(temp)
        legacy_cache = args.legacy_ocr_cache or cache_dir / "legacy-train-val.json"
        old_train, old_val = existing_data(legacy_cache)
        control, thresholds, control_history = fit("released_data_refit", old_train, old_val)
        verification = verify_control(control, thresholds, control_history)
        print("Verified released ranker and thresholds by refitting.", flush=True)
        refs, ocr, observed_hash = column_pages("train", cache_dir)
        additional = [encode(row) for row in refs] + ocr
        model, thresholds, history = fit("augmented_data_refit", old_train + additional, old_val)
        export(model, thresholds, WEIGHTS)
        save(OUT / "training.json", {
            "scope": "KIE ranker only. Layout CNN, OCR, candidates, features, rules and backfill fixed.",
            "original_data": "180 training documents each as transcript, PSM 6 OCR and four seeded "
                             "legacy perturbations; 24 original OCR validation pages for both fits.",
            "added_data": "One transcript and one native whole-page PSM 6 OCR view per new train render.",
            "added_training_page_ids": [row["id"] for row in refs],
            "added_training_document_ids": sorted({row["document"] for row in refs}),
            "added_training_family_ids": sorted({row["family"] for row in refs}),
            "validation_ids": [page.record["id"] for page in old_val],
            "fit": {"seed": SEED, "steps": STEPS, "batch": 256, "optimizer": "AdamW",
                    "lr": .002, "weight_decay": .001, "loss": "per-class count^-0.5 weighted cross entropy",
                    "layers": [DIM, 64, 24, 4], "activation": "ReLU",
                    "selection": "Every 20 steps maximize old validation field matches, minimize wrong "
                                 "non-null, then prefer earliest checkpoint. Same per-field cutoffs as "
                                 "released fitting procedure: -2, 0, 2, 4, 6."},
            "control_fit": control_history, "control_verification": verification, "augmented_fit": history,
            "environment": {"python": platform.python_version(), "torch": torch.__version__,
                            "onnx": onnx.__version__, "onnxruntime": ort.__version__,
                            "tesseract": subprocess.check_output(["tesseract", "--version"], text=True).splitlines()[0]},
            "train_val_cache_sha256": {"legacy": digest(legacy_cache), "columns_train": observed_hash},
            "artifacts_sha256": {p.relative_to(ROOT).as_posix(): digest(p) for p in sorted(WEIGHTS.iterdir())},
            "source_sha256": {f: digest(ROOT / f) for f in (
                "experiments/columns/fit.py", "train_learned_kie.py", "doclab/learned_kie.py",
                "doclab/learned_kie_data.py", "doclab/forms.py", "models/layout.onnx")},
        })
        print(f"Froze {WEIGHTS.relative_to(ROOT)} at step {history['selection']['step']}.", flush=True)


if __name__ == "__main__":
    main()
