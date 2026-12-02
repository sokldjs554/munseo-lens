"""Check frozen augmented ranker exports on whole-page OCR from column validation.

Timings cover one CPU inference call with the candidate matrix for one page.
"""
import argparse
from collections import Counter
import json
import platform
import tempfile
from pathlib import Path
from time import perf_counter_ns
from types import SimpleNamespace

import numpy as np
import onnx
import onnxruntime as ort
import torch

from doclab.forms import backfill_fields
from doclab.learned_kie import FIELDS, select
from doclab.pipeline import extract_fields
from experiments.columns.fit import OUT, WEIGHTS, column_pages
from train_learned_kie import Ranker, digest, save, stats

METHODS = ("pytorch_fp32", "onnx_fp32", "onnx_int8")


def make_runners(matrices):
    model = Ranker().eval()
    model.load_state_dict(torch.load(WEIGHTS / "kie_ranker.pt", map_location="cpu", weights_only=True))
    tensors = [torch.from_numpy(x) for x in matrices]
    runners = {"pytorch_fp32": lambda i: model(tensors[i]).numpy()}
    for method, filename in (("onnx_fp32", "kie_ranker.onnx"), ("onnx_int8", "kie_ranker.int8.onnx")):
        options = ort.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        session = ort.InferenceSession(str(WEIGHTS / filename), options, providers=["CPUExecutionProvider"])
        feeds = [{"features": x} for x in matrices]
        runners[method] = lambda i, s=session, f=feeds: s.run(["logits"], f[i])[0]
    return runners


def checked_outputs(pages, runners):
    thresholds = json.loads((WEIGHTS / "kie_config.json").read_text())["thresholds"]
    predictions, evidence, hybrids, all_logits = {}, {}, {}, {}
    for method in METHODS:
        fields, spans, hybrid_fields, logit_batches = [], [], [], []
        for i, page in enumerate(pages):
            logits = runners[method](i)
            margins = [v[FIELDS.index(c.field)] - v[-1] for c, v in zip(page.proposals, logits)]
            result = select(page.proposals, margins, thresholds)
            fields.append(result["fields"])
            spans.append({k: (v["region"], v["normalized_line_span"]) if v else None
                          for k, v in result["evidence"].items()})
            rule_fields, indices, warnings = extract_fields(page.record["regions"], "onnx")
            rule_output = {**page.record, "fields": rule_fields, "evidence": indices, "warnings": warnings}
            # Use the shipped rule/backfill policy with the logits from this backend.
            ranker = SimpleNamespace(extract=lambda regions, width, height: result)
            hybrid_fields.append(backfill_fields(rule_output, ranker)["fields"])
            logit_batches.append(logits)
        predictions[method], evidence[method], hybrids[method] = fields, spans, hybrid_fields
        all_logits[method] = np.concatenate(logit_batches)
    np.testing.assert_allclose(all_logits["onnx_fp32"], all_logits["pytorch_fp32"], rtol=1e-4, atol=1e-4)
    comparisons = {}
    for ref, exp in (("pytorch_fp32", "onnx_fp32"), ("onnx_fp32", "onnx_int8")):
        reference, candidate = all_logits[ref], all_logits[exp]
        field_differences, span_differences, backfill_differences = [], [], []
        for i, page in enumerate(pages):
            for f in FIELDS:
                for values, differences in ((predictions, field_differences), (evidence, span_differences),
                                            (hybrids, backfill_differences)):
                    a, b = values[ref][i][f], values[exp][i][f]
                    if a != b:
                        differences.append({"id": page.record["id"], "field": f,
                                            "reference": a, "candidate": b})
        comparisons[f"{ref}_vs_{exp}"] = {
            "mean_abs_logit_delta": float(np.abs(reference - candidate).mean()),
            "max_abs_logit_delta": float(np.abs(reference - candidate).max()),
            "candidate_argmax_mismatches": int(np.sum(reference.argmax(1) != candidate.argmax(1))),
            "ranker_field_differences": field_differences, "ranker_span_differences": span_differences,
            "rules_then_ranker_field_differences": backfill_differences,
        }
    return {"ranker_only": {m: stats(pages, predictions[m]) for m in METHODS},
            "rules_then_ranker": {m: stats(pages, hybrids[m]) for m in METHODS}, "comparisons": comparisons}


def measure(page_count, runners, repeats):
    rng = np.random.default_rng(3021)
    for _ in range(5):
        for i in range(page_count):
            for method in METHODS:
                runners[method](i)
    durations = {m: [] for m in METHODS}
    for _ in range(repeats):
        per_pass = {m: [] for m in METHODS}
        for i in rng.permutation(page_count).tolist():
            for method in rng.permutation(METHODS):
                runner = runners[method]
                start = perf_counter_ns()
                runner(i)
                per_pass[method].append(perf_counter_ns() - start)
        for m in METHODS:
            durations[m].append(per_pass[m])
    result = {}
    for m, passes in durations.items():
        us = np.array(passes) / 1000
        result[m] = {"calls": us.size, "per_page_median_us": float(np.median(us)),
                     "per_page_p95_us": float(np.percentile(us, 95)),
                     "median_full_pass_ms": float(np.median(us.sum(axis=1)) / 1000)}
    fp = np.asarray(durations["onnx_fp32"]).sum(axis=1)
    quantized = np.asarray(durations["onnx_int8"]).sum(axis=1)
    return {"runtimes": result, "paired_full_pass_median_fp32_over_int8": float(np.median(fp / quantized))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", type=Path)
    parser.add_argument("--repeats", type=int, default=100)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("At least one timed pass is required.")
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    with tempfile.TemporaryDirectory() as temp, torch.inference_mode():
        _, pages, observed_hash = column_pages("val", args.cache_dir or Path(temp))
        matrices = [p.x for p in pages]
        if any(len(x) == 0 for x in matrices):
            raise ValueError("A validation page had no candidates; specify how to time abstention.")
        runners = make_runners(matrices)
        correctness = checked_outputs(pages, runners)
        cpuinfo = Path("/proc/cpuinfo")
        cpu = next((line.split(":", 1)[1].strip() for line in cpuinfo.read_text().splitlines()
                    if line.startswith("model name")), platform.machine()) if cpuinfo.exists() else platform.machine()
        report = {
            "scope": "One augmented KIE forward pass per nonempty native whole-page validation OCR matrix, "
                     "CPU, single thread per runtime, precomputed contiguous FP32 features. Excludes image "
                     "decoding, OCR, layout CNN, candidate generation, selection, I/O and session initialization.",
            "split": "column validation only; post-fit export diagnostic",
            "page_ids": [p.record["id"] for p in pages], "candidates_per_page": [len(x) for x in matrices],
            "cpu": cpu, "platform": platform.platform(), "providers": ["CPUExecutionProvider"],
            "ort": ort.__version__, "torch": torch.__version__, "quantization": "ORT dynamic signed INT8 weights",
            "int8_operators": dict(Counter(n.op_type for n in onnx.load(
                WEIGHTS / "kie_ranker.int8.onnx").graph.node)),
            "warmup_passes": 5, "timed_passes": args.repeats,
            "timing_order": "Same page features, shuffled page and interleaved backend order, NumPy seed 3021.",
            "bytes": {p.name: p.stat().st_size for p in sorted(WEIGHTS.glob("kie_ranker.*"))},
            "weight_sha256": {p.name: digest(p) for p in sorted(WEIGHTS.glob("kie_ranker.*"))},
            "ocr_cache_sha256": observed_hash,
            "correctness": correctness, "timing": measure(len(pages), runners, args.repeats),
        }
        save(OUT / "training-benchmark.json", report)
        print(json.dumps({"bytes": report["bytes"], "timing": report["timing"],
                          "comparisons": correctness["comparisons"]}, indent=2))


if __name__ == "__main__":
    main()
