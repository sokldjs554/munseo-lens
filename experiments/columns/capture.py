"""Capture factorial outputs, verify a fresh replay, or time uncached page recognition."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
from time import perf_counter_ns

import numpy as np
import onnxruntime
from PIL import Image, __version__ as pillow_version

from doclab.forms import scaled_regions
from doclab.model import ROOT
from experiments.columns.data import CORPUS
from experiments.columns.infer import ARMS, HERE, ColumnReader, column_regions

RUNS = HERE / "runs"
DISCOVERY = "new-settlement-01-clean"
SETS = ("discovery", "test", "regression")


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, sort_keys=True,
                               separators=(",", ":"), allow_nan=False)+"\n", encoding="utf8")


def inputs(name):
    lock = read(CORPUS / "input-lock.json")
    if name == "test":
        base, path = CORPUS, CORPUS / "test.json"
        expected = lock["manifest_sha256"]["test"]
    elif name == "regression":
        base, path = ROOT, ROOT / "data/manifest.json"
        expected = lock["legacy_manifest_sha256"]["legacy"]
    else:
        base = ROOT / "experiments/unseen_forms"
        path = base / "manifest.json"
        expected = lock["legacy_manifest_sha256"]["discovery_suite"]
    if digest(path) != expected:
        raise ValueError(f"Reference manifest mismatch: {path}")
    files = []
    for doc in read(path):
        if name == "discovery" and doc["id"] != DISCOVERY:
            continue
        if name == "regression" and doc["split"] != "test":
            continue
        file = base / doc["image"]
        checksum = digest(file)
        if name == "test" and checksum != lock["image_sha256"][doc["image"]]:
            raise ValueError(f"Image checksum mismatch: {file}")
        files.append((doc["id"], file, checksum))
    return files


def locked_hashes():
    paths = [HERE/"infer.py", HERE/"fit.py", HERE/"protocol.json", CORPUS/"input-lock.json",
             ROOT/"assets/tessdata/kor.traineddata", ROOT/"models/layout.onnx"]
    paths += [ROOT/"doclab"/f for f in ["forms.py", "pipeline.py", "model.py", "learned_kie.py"]]
    for directory in (ROOT/"models", HERE/"weights/augmented"):
        paths.extend(directory / f for f in ["kie_config.json", "kie_ranker.onnx"])
    return {str(p.relative_to(ROOT)): digest(p) for p in paths}


def capture(readers, dataset):
    rows = []
    for doc_id, file, checksum in inputs(dataset):
        with Image.open(file) as image:
            native = scaled_regions(image, 1.0)
            panels = column_regions(image, native=native)
            outputs = {arm: reader.reader.predict(image, lines=panels if arm in ("both", "columns") else native)
                       for arm, reader in readers.items()}
        rows.append({"id": doc_id, "image_sha256": checksum, "outputs": outputs})
    return rows


def compare_archive(rows, dataset):
    if dataset == "discovery":
        archive = read(ROOT / "experiments/unseen_forms/predictions.json")
        expected = {r["id"]:r["outputs"]["current"] for r in archive}
    elif dataset == "regression":
        expected = read(ROOT / "demo/forms-v2.json")["runs"]
    else:
        return None
    return {"pages":len(rows), "identical_v3_baselines":
            sum(row["outputs"]["baseline"] == expected[row["id"]] for row in rows)}


def benchmark(readers, repetitions):
    """Each observation starts before opening the PNG. No OCR reuse between arms."""
    files = inputs("test")
    expected = {r["id"]:r["outputs"] for r in read(RUNS/"test.json")}
    # Preload runtimes, and warm each full execution path on the discovery page.
    _, warmup, _ = inputs("discovery")[0]
    for reader in readers.values():
        with Image.open(warmup) as image:
            reader.predict(image)
    samples = []
    for repeat in range(repetitions):
        for index, (doc_id, file, _) in enumerate(files):
            offset = (index+repeat) % len(ARMS)
            for arm in ARMS[offset:]+ARMS[:offset]:
                start = perf_counter_ns()
                with Image.open(file) as image:
                    output = readers[arm].predict(image)
                ms = (perf_counter_ns()-start)/1e6
                if output != expected[doc_id][arm]:
                    raise ValueError(f"Fresh full inference disagrees with capture: {doc_id}/{arm}")
                samples.append({"document":doc_id,"repeat":repeat+1,"arm":arm,"ms":round(ms,3)})
        print(f"Timed full pass {repeat+1}/{repetitions}", flush=True)
    summary = {}
    for arm in ARMS:
        ms = [s["ms"] for s in samples if s["arm"] == arm]
        summary[arm] = {"n":len(ms), "p50_ms":float(np.percentile(ms,50)),
                        "p95_ms":float(np.percentile(ms,95))}
    return {"scope":"Single process, serial batch 1, preloaded models, warm filesystem; PNG open/decode "
                    "through fresh Tesseract, role prediction and KIE. No cached regions. Each test page "
                    "and arm once per pass, rotated arm order; inference compared to captured output.",
            "test_pages":len(files), "repetitions":repetitions, "fresh_exact_matches":len(samples),
            "summary":summary, "samples":samples, "runtime":environment()}


def environment():
    return {"python":platform.python_version(),"platform":platform.platform(),"pillow":pillow_version,
            "numpy":np.__version__,"onnxruntime":onnxruntime.__version__,
            "tesseract":subprocess.check_output(["tesseract","--version"], text=True).splitlines()[0],
            "inference_device":"CPU","tesseract_omp_thread_limit":1,"onnx_intra_inter_threads":1}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("capture","verify","benchmark"))
    parser.add_argument("--set", choices=SETS, action="append", dest="sets")
    parser.add_argument("--repetitions", type=int, default=2)
    args = parser.parse_args()
    if args.repetitions < 2:
        parser.error("--repetitions must be at least 2")
    os.environ["MUNSEO_TESSDATA"] = str(ROOT/"assets/tessdata")
    RUNS.mkdir(exist_ok=True)
    readers = {arm:ColumnReader(arm) for arm in ARMS}
    if args.phase == "benchmark":
        write(RUNS/"timing.json", benchmark(readers,args.repetitions))
        return
    for name in args.sets or SETS:
        rows = capture(readers, name)
        path = RUNS / (name+".json")
        if args.phase == "capture":
            write(path, rows)
        elif rows != read(path):
            raise ValueError(f"Fresh OCR replay differs from {path}")
        audit = {"pages":len(rows),"prediction_sha256":digest(path),"runtime":environment(),
                 "artifact_sha256":locked_hashes(),"archived_baseline":compare_archive(rows,name)}
        if args.phase == "verify":
            frozen = read(RUNS / (name+"-capture.json"))
            if (audit["artifact_sha256"] != frozen["artifact_sha256"]
                    or audit["prediction_sha256"] != frozen["prediction_sha256"]):
                raise ValueError(f"Frozen assets or outputs changed since capture: {name}")
            audit["exact_replay_by_arm"] = {arm:len(rows) for arm in ARMS}
        write(RUNS / (name+"-"+args.phase+".json"), audit)
        print(name, args.phase, len(rows), digest(path), audit["archived_baseline"], flush=True)


if __name__ == "__main__":
    main()
