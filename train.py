"""Fit both layout variants, calibrate INT8 on train only, and benchmark held-out crops."""
import argparse
import copy
from dataclasses import dataclass
import json
import platform
from time import perf_counter

import numpy as np
import torch
from PIL import Image

from doclab.model import LayoutPredictor, ROOT, ROLES, WEIGHTS, line_inputs
from doclab.torch_layout import LineRoleNet

SEED = 2026
STEPS = 350
BATCH = 64


@dataclass
class Examples:
    crops: np.ndarray
    geometry: np.ndarray
    labels: np.ndarray
    documents: np.ndarray
    qualities: np.ndarray


def examples(records, jitter=False):
    rng = np.random.default_rng(SEED)
    batches, geom, labels, documents, qualities = [], [], [], [], []
    for doc in records:
        regions = doc["regions"]
        original = [r["box"] for r in regions]
        with Image.open(ROOT / doc["image"]) as image:
            for attempt in range(2 if jitter else 1):
                boxes = original
                if attempt:
                    boxes = []
                    for x1, y1, x2, y2 in original:
                        # Loose or slightly clipped OCR line boxes use height-scaled edge offsets.
                        d = max(1, round((y2 - y1) * 0.14))
                        offsets = rng.integers(-d, d + 1, size=4)
                        boxes.append([x1 + offsets[0], y1 + offsets[1], x2 + offsets[2], y2 + offsets[3]])
                crops, geometry = line_inputs(image, boxes)
                batches.append(crops)
                geom.append(geometry)
                labels.extend(ROLES.index(r["role"]) for r in regions)
                documents.extend([doc["id"]] * len(regions))
                qualities.extend([doc["quality"]] * len(regions))
    return Examples(np.concatenate(batches), np.concatenate(geom), np.asarray(labels),
                    np.asarray(documents), np.asarray(qualities))


def metrics(truth, predicted):
    counts = np.zeros((len(ROLES), len(ROLES)), dtype=int)
    np.add.at(counts, (truth, predicted), 1)
    correct = np.diag(counts)
    f1 = 2 * correct / np.maximum(counts.sum(axis=0) + counts.sum(axis=1), 1)
    return {"lines": len(truth), "accuracy": float(correct.sum() / len(truth)),
            "macro_f1": float(f1.mean()), "f1": dict(zip(ROLES, f1.tolist())),
            "confusion": counts.tolist()}


def forward_batches(model, crops, geometry):
    return np.concatenate([model.logits(crops[i:i + BATCH], geometry[i:i + BATCH])
                           for i in range(0, len(crops), BATCH)])


def fit(train, val, steps, name, *, factory=LineRoleNet, weight_path=None):
    torch.manual_seed(SEED)
    model = factory()
    opt = torch.optim.AdamW(model.parameters(), lr=0.003, weight_decay=0.0005)
    x, g, y = (torch.from_numpy(v) for v in (train.crops, train.geometry, train.labels))
    vx, vg, vy = (torch.from_numpy(v) for v in (val.crops, val.geometry, val.labels))
    class_weights = 1 / torch.bincount(y).float().sqrt()
    rng = torch.Generator().manual_seed(SEED)
    best = (-1, -float("inf"))
    history = []
    for step in range(1, steps + 1):
        model.train()
        indices = torch.randint(len(y), (BATCH,), generator=rng)
        logits = model(x[indices], g[indices])
        loss = torch.nn.functional.cross_entropy(logits, y[indices], weight=class_weights)
        opt.zero_grad()
        loss.backward()
        opt.step()
        if step % 25 == 0 or step == steps:
            model.eval()
            with torch.inference_mode():
                outputs = torch.cat([model(a, b) for a, b in zip(vx.split(BATCH), vg.split(BATCH))])
                val_loss = torch.nn.functional.cross_entropy(outputs, vy).item()
            score = metrics(val.labels, outputs.argmax(1).numpy())["macro_f1"]
            history.append({"step": step, "val_macro_f1": score, "val_loss": val_loss})
            if (score, -val_loss) > best:
                best = (score, -val_loss)
                state = copy.deepcopy(model.state_dict())
                best_step = step
    torch.save(state, weight_path or ROOT / "models" / WEIGHTS[name])
    print(f"{name} val macro F1 {best[0]:.4f}, checkpoint step {best_step}", flush=True)
    return {"train_documents": int(len(np.unique(train.documents))), "train_line_views": len(y),
            "selected_step": best_step, "validation": history}


def export(calibration):
    import onnx
    from onnxruntime.quantization import CalibrationDataReader, QuantFormat, QuantType, quantize_static
    from onnxruntime.quantization.shape_inference import quant_pre_process
    from tempfile import TemporaryDirectory
    from pathlib import Path

    model = LayoutPredictor("improved").model
    model_dir = ROOT / "models"
    path = model_dir / WEIGHTS["onnx"]
    inputs = (torch.from_numpy(calibration.crops[:4]), torch.from_numpy(calibration.geometry[:4]))
    names = ("crops", "geometry", "logits")
    with TemporaryDirectory() as scratch:
        raw = Path(scratch) / "export.onnx"
        torch.onnx.export(model, inputs, str(raw), input_names=list(names[:2]),
                          output_names=list(names[2:]), opset_version=17, dynamo=False,
                          dynamic_axes={name: {0: "lines"} for name in names})
        quant_pre_process(str(raw), str(path), skip_optimization=True)
    onnx.checker.check_model(str(path))

    class Reader(CalibrationDataReader):
        def __init__(self):
            indices = np.random.default_rng(SEED).permutation(len(calibration.labels))[:384]
            self.batches = iter({"crops": calibration.crops[batch], "geometry": calibration.geometry[batch]}
                                for batch in np.array_split(indices, 12))

        def get_next(self):
            return next(self.batches, None)

    int8_path = model_dir / WEIGHTS["int8"]
    quantize_static(str(path), str(int8_path), Reader(), quant_format=QuantFormat.QDQ,
                    activation_type=QuantType.QInt8, weight_type=QuantType.QInt8,
                    per_channel=True, op_types_to_quantize=["Conv", "Gemm"])
    onnx.checker.check_model(str(int8_path))


def benchmark(test):
    import onnx
    import onnxruntime

    result = {"torch_version": torch.__version__, "onnx_version": onnx.__version__,
              "onnxruntime_version": onnxruntime.__version__, "python": platform.python_version(),
              "architecture": platform.machine(), "threads": 1, "batch_size": 8,
              "warmup": 30, "repetitions": 240, "quant_calibration_train_views": 384,
              "roles": list(ROLES), "backends": {}}
    try:
        from pathlib import Path
        result["processor"] = next(row.split(":", 1)[1].strip() for row in
                                   Path("/proc/cpuinfo").read_text().splitlines() if row.startswith("model name"))
    except (OSError, StopIteration):
        result["processor"] = platform.processor()
    # Cycle through identical tensors for all backends. Timings exclude image preprocessing and OCR.
    batches = [(test.crops[i:i + 8], test.geometry[i:i + 8]) for i in range(0, len(test.labels) - 7, 8)]
    reference = None
    for variant, filename in WEIGHTS.items():
        model = LayoutPredictor(variant)
        logits = forward_batches(model, test.crops, test.geometry)
        guess = logits.argmax(1)
        report = metrics(test.labels, guess)
        report["by_quality"] = {}
        for quality in np.unique(test.qualities):
            subset = test.qualities == quality
            report["by_quality"][quality] = metrics(test.labels[subset], guess[subset])["accuracy"]
        report["model_bytes"] = (ROOT / "models" / filename).stat().st_size
        if variant == "improved":
            reference = logits
        if variant in ("onnx", "int8"):
            report["argmax_agreement_with_pytorch"] = float(np.mean(guess == reference.argmax(1)))
            report["max_abs_logit_difference"] = float(np.max(np.abs(logits - reference)))
        for j in range(result["warmup"]):
            model.logits(*batches[j % len(batches)])
        durations = []
        for j in range(result["repetitions"]):
            inputs = batches[j % len(batches)]
            start = perf_counter()
            model.logits(*inputs)
            durations.append(1000 * (perf_counter() - start))
        report["p50_ms"], report["p95_ms"] = np.percentile(durations, [50, 95]).tolist()
        report["batch_throughput_lines_per_second"] = 8000 / np.mean(durations)
        result["backends"][variant] = report
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--steps", type=int, default=STEPS)
    args = parser.parse_args()
    if args.steps < 1:
        parser.error("--steps must be positive")
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    records = json.loads((ROOT / "data/manifest.json").read_text())
    train = [d for d in records if d["split"] == "train"]
    val = examples([d for d in records if d["split"] == "val"])
    (ROOT / "models").mkdir(exist_ok=True)
    (ROOT / "experiments").mkdir(exist_ok=True)
    clean = examples([d for d in train if d["quality"] == "clean"])
    history = {"seed": SEED, "steps": args.steps, "batch_size": BATCH, "selection": "max val macro F1, then min val cross entropy"}
    history["baseline"] = fit(clean, val, args.steps, "baseline")
    robust = examples(train, jitter=True)
    history["improved"] = fit(robust, val, args.steps, "improved")
    (ROOT / "experiments/model_training.json").write_text(json.dumps(history, indent=2) + "\n")
    export(robust)
    test = examples([d for d in records if d["split"] == "test"])
    result = benchmark(test)
    (ROOT / "experiments/model_benchmark.json").write_text(json.dumps(result, indent=2) + "\n")
    for name, row in result["backends"].items():
        print(f"{name}: acc={row['accuracy']:.4f}, macro-F1={row['macro_f1']:.4f}, p50={row['p50_ms']:.3f} ms")


if __name__ == "__main__":
    main()
