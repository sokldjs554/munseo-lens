"""Run or verify the locked selective reread comparison. See protocol.md for denominators."""
import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
from importlib.metadata import version
from itertools import combinations
import json
from pathlib import Path
import os
import platform
import subprocess
import tempfile
from time import perf_counter_ns

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CORPUS = HERE / "corpus"
FREEZE = HERE / "freeze.json"
DEFAULT_RESULTS = HERE / "results"
FIELDS = ("issuer", "date", "amount")
ARMS = ("baseline", "always", "selective")
STATES = ("exact", "wrong", "held", "appropriate_null")
SEED = 73121
DRAWS = 10000
IDENTITY = ("id", "document", "family", "quality")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def json_bytes(data):
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf8")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def key(path):
    return str(path.resolve().relative_to(ROOT))


def verify_lock():
    if FREEZE.read_bytes() != git("show", f"HEAD:{key(FREEZE)}"):
        raise ValueError("freeze.json must match committed HEAD")
    lock = json.loads(FREEZE.read_bytes())
    files = lock["files"]
    manifest = CORPUS / "test.json"
    policy = HERE / "policy.py"
    required = {key(p) for p in (manifest, policy, Path(__file__), HERE / "protocol.md")}
    if not required <= files.keys():
        raise ValueError(f"Missing freeze entries {required - files.keys()}")
    for rel, expected in files.items():
        path = ROOT / rel
        if key(path) != rel or digest(path) != expected:
            raise ValueError(f"Frozen file mismatch: {rel}")
    for commit_name, path in (("policy_commit", policy), ("corpus_commit", manifest)):
        commit = lock[commit_name]
        if git("rev-parse", "--verify", commit + "^{commit}").decode().strip() != commit:
            raise ValueError(f"Expected immutable full commit for {commit_name}")
        if path.read_bytes() != git("show", f"{commit}:{key(path)}"):
            raise ValueError(f"Frozen version differs from {commit_name}: {path}")
    refs = json.loads(manifest.read_bytes())
    validate_refs(refs)
    hashes = {}
    for ref in refs:
        path = (CORPUS / ref["image"]).resolve()
        path.relative_to(CORPUS)
        hashes[ref["id"]] = files[key(path)]
    if len(set(hashes.values())) != len(refs):
        raise ValueError("Duplicate test image bytes")
    return refs, hashes, {k: lock[k] for k in ("policy_commit", "corpus_commit")} | {
        "freeze_sha256": digest(FREEZE), "manifest_sha256": digest(manifest),
        "evaluator_sha256": digest(Path(__file__)), "policy_sha256": digest(policy)}


def valid_fields(fields):
    return set(fields) == set(FIELDS) and all(v is None or isinstance(v, str) and v.strip() for v in fields.values())


def validate_refs(refs):
    ids, pairs, docs = set(), set(), {}
    if not refs:
        raise ValueError("Empty test suite")
    for ref in refs:
        if not valid_fields(ref["fields"]) or not all(isinstance(ref[k], str) and ref[k] for k in IDENTITY):
            raise ValueError("Incomplete test reference")
        page, doc, fam, quality = (ref[k] for k in IDENTITY)
        if page in ids or (doc, quality) in pairs:
            raise ValueError(f"Duplicate page or transaction/quality: {page}")
        if docs.setdefault(doc, (fam, ref["fields"])) != (fam, ref["fields"]):
            raise ValueError(f"Inconsistent family or answers across transaction: {doc}")
        ids.add(page)
        pairs.add((doc, quality))


def arm_order(page_index, repeat):
    start = (page_index + repeat - 1) % len(ARMS)
    return ARMS[start:] + ARMS[:start]


def field_state(expected, value):
    if value is None:
        return "appropriate_null" if expected is None else "held"
    return "exact" if value == expected else "wrong"


def validate_prediction(output):
    audit = output["audit"]
    if not valid_fields(output["fields"]) or type(audit["reread"]) is not bool or not isinstance(audit["reason"], str):
        raise ValueError("Incomplete field values or gate audit")
    calls = audit["crop_ocr_calls"]
    if type(calls) is not int or calls < 0 or bool(calls) != audit["reread"]:
        raise ValueError("Actual OCR calls disagree with reread flag")
    for field in FIELDS:
        if not isinstance(audit["fields"][field]["reason"], str):
            raise ValueError(f"Missing field decision: {field}")


def check_runs(refs, rows, repeats, hashes):
    if repeats < 2:
        raise ValueError("At least two fresh repetitions are required")
    expected = {(ref["id"], arm, r): (ref, pos) for i, ref in enumerate(refs)
                for r in range(1, repeats + 1) for pos, arm in enumerate(arm_order(i, r))}
    first, ms, seen = {}, defaultdict(list), set()
    for run in rows:
        run_key = (run["id"], run["arm"], run["repeat"])
        if run_key not in expected or run_key in seen:
            raise ValueError(f"Extra or duplicate observation: {run_key}")
        seen.add(run_key)
        ref, position = expected[run_key]
        if run["position"] != position or any(run[k] != ref[k] for k in IDENTITY):
            raise ValueError(f"Incorrect arm order or transaction/page identity: {run_key}")
        if hashes is not None and run["image_sha256"] != hashes[run["id"]]:
            raise ValueError(f"Input hash changed: {run_key}")
        elapsed = run["elapsed_ns"]
        if type(elapsed) is not int or elapsed <= 0:
            raise ValueError(f"Invalid timed observation: {run_key}")
        pair = run_key[:2]
        output = run["prediction"]
        validate_prediction(output)
        if first.setdefault(pair, output) != output:
            raise ValueError(f"Output or audit changed across repetitions: {pair}")
        ms[pair].append(elapsed / 1e6)
    if len(seen) != len(expected):
        raise ValueError("Incomplete page/arm/repeat coverage")
    return first, ms


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def tally(pages, arm):
    counts = Counter()
    per_field = {field: Counter(dict.fromkeys(STATES, 0)) for field in FIELDS}
    times, reasons = [], Counter()
    for page in pages:
        entry = page["arms"][arm]
        states = entry["states"]
        for field, state in states.items():
            counts[state] += 1
            per_field[field][state] += 1
            counts["wrong_on_absent"] += state == "wrong" and page["fields"][field] is None
        counts["fully_answerable_pages"] += all(v is not None for v in page["fields"].values())
        counts["all_decisions_correct"] += all(s in ("exact", "appropriate_null") for s in states.values())
        counts["fully_answered_correct"] += all(s == "exact" for s in states.values())
        counts["reread_pages"] += entry["reread"]
        reasons[entry["reason"]] += 1
        times.extend(entry["ms"])
    slots = len(pages) * len(FIELDS)
    filled = counts["exact"] + counts["wrong"]
    return {
        "wrong": counts["wrong"], "wrong_on_absent": counts["wrong_on_absent"],
        "fully_answered_correct": counts["fully_answered_correct"], "fully_answerable_pages": counts["fully_answerable_pages"],
        "all_decisions_correct": counts["all_decisions_correct"], "pages": len(pages),
        "transactions": len({p["document"] for p in pages}), "slots": slots, "exact": counts["exact"], "filled": filled,
        "held": counts["held"] + counts["appropriate_null"], "appropriate_null": counts["appropriate_null"],
        "withheld_answerable": counts["held"], "coverage": ratio(filled, slots),
        "wrong_per_filled": ratio(counts["wrong"], filled), "field_states": per_field,
        "median_ms": float(np.median(times)), "timed_runs": len(times),
        "reread_pages": counts["reread_pages"], "reread_fraction": ratio(counts["reread_pages"], len(pages)),
        "gate_reasons": dict(reasons)}


def transitions(pages):
    result = {}
    for old, new in combinations(ARMS, 2):
        table = {f: {s: dict.fromkeys(STATES, 0) for s in STATES} for f in (*FIELDS, "all_fields")}
        for page in pages:
            for f in FIELDS:
                source = page["arms"][old]["states"][f]
                dest = page["arms"][new]["states"][f]
                table[f][source][dest] += 1
                table["all_fields"][source][dest] += 1
        result[f"{old}_to_{new}"] = table
    return result


def paired(transactions, families):
    """Resample complete transactions within family; same draws for every arm."""
    metrics = (("wrong_per_page", "wrong", "pages"), ("fully_answered_correct_rate", "fully_answered_correct", "fully_answerable_pages"),
               ("all_decisions_correct_rate", "all_decisions_correct", "pages"), ("exact_per_slot", "exact", "slots"),
               ("held_per_slot", "held", "slots"))
    rng = np.random.default_rng(SEED)
    # Trailing dimensions are arm, estimand, and numerator/denominator.
    shape = (len(ARMS), len(metrics), 2)
    observed = np.zeros(shape)
    draws = np.zeros((DRAWS, *shape))
    for family in sorted(set(families.values())):
        ids = sorted(doc for doc, fam in families.items() if family == fam)
        clusters = np.array([[[[transactions[doc][arm][k] for k in (n, d)]
                               for _, n, d in metrics] for arm in ARMS] for doc in ids])
        observed += clusters.sum(axis=0)
        sampled = rng.integers(len(ids), size=(DRAWS, len(ids)))
        for column in sampled.T:
            draws += clusters[column]
    results = {}
    for i, j in combinations(range(len(ARMS)), 2):
        effects = {}
        for m, (name, _, _) in enumerate(metrics):
            den = observed[i, m, 1]
            valid = draws[:, i, m, 1] > 0
            delta = ratio(observed[j, m, 0] - observed[i, m, 0], den)
            clean = draws[valid]
            differences = (clean[:, j, m, 0] - clean[:, i, m, 0]) / clean[:, i, m, 1]
            effects[name] = {"delta": delta, "ci95": np.percentile(differences, (2.5, 97.5)).tolist() if valid.any() else None,
                             "valid_draws": int(valid.sum())}
        results[f"{ARMS[i]}_to_{ARMS[j]}"] = effects
    return results


def score(refs, rows, repeats, hashes=None):
    validate_refs(refs)
    outputs, times = check_runs(refs, rows, repeats, hashes)
    groups, docs = defaultdict(list), defaultdict(list)
    families = {}
    for ref in refs:
        page = {k: ref[k] for k in (*IDENTITY, "fields")}
        page["arms"] = {}
        for arm in ARMS:
            out = outputs[ref["id"], arm]
            states = {f: field_state(ref["fields"][f], out["fields"][f]) for f in FIELDS}
            page["arms"][arm] = {"states": states, "ms": times[ref["id"], arm], "reread": out["audit"]["reread"],
                                 "reason": out["audit"]["reason"]}
        groups["overall"].append(page)
        for k in ("family", "quality"):
            groups[f"{k}/{ref[k]}"].append(page)
        groups["family_quality/" + ref["family"] + "/" + ref["quality"]].append(page)
        groups["selective_reread/" + str(page["arms"]["selective"]["reread"]).lower()].append(page)
        docs[ref["document"]].append(page)
        families[ref["document"]] = ref["family"]
    transactions = {doc: {arm: tally(pages, arm) for arm in ARMS} for doc, pages in docs.items()}
    all_views = {}
    for arm in ARMS:
        entries = [s[arm] for s in transactions.values()]
        all_views[arm] = {"transactions": len(entries),
                          "fully_answerable_transactions": sum(e["fully_answerable_pages"] == e["pages"] for e in entries),
                          "all_views_fully_answered_correct": sum(e["fully_answered_correct"] == e["pages"] for e in entries),
                          "all_views_all_decisions_correct": sum(e["all_decisions_correct"] == e["pages"] for e in entries)}
    return {"all_views": all_views, "groups": {g: {a: tally(pages, a) for a in ARMS} for g, pages in groups.items()},
            "transitions": transitions(groups["overall"]),
            "transitions_by_selective_reread": {g: transitions(p) for g, p in groups.items() if g.startswith("selective_reread/")},
            "transactions": transactions, "paired": paired(transactions, families),
            "bootstrap": {"sampling_unit": "transaction within family, preserving paired views",
                          "draws": DRAWS, "seed": SEED, "interval": "percentile, 95%, new arm minus old arm"}}


def capture(refs, hashes, repeats, path, readers):
    with gzip.open(path, "wb") as stream:
        for repeat in range(1, repeats + 1):
            for i, ref in enumerate(refs):
                for position, arm in enumerate(arm_order(i, repeat)):
                    start = perf_counter_ns()
                    with Image.open(CORPUS / ref["image"]) as source:
                        if source.format != "PNG":
                            raise ValueError("Expected sealed PNG input")
                        with source.convert("RGB") as image:
                            output = readers[arm].predict(image)
                    elapsed = perf_counter_ns() - start
                    row = {k: ref[k] for k in IDENTITY}
                    stream.write(json_bytes(dict(row, repeat=repeat, position=position, arm=arm,
                                                 image_sha256=hashes[ref["id"]], elapsed_ns=elapsed, prediction=output)))
                print(f"repetition {repeat}/{repeats}, page {i+1}/{len(refs)}", flush=True)


def from_log(path, refs, hashes, repeats):
    with gzip.open(path, "rt", encoding="utf8") as stream:
        return score(refs, (json.loads(line) for line in stream), repeats, hashes)


def run(output, repeats):
    if repeats < 2 or output.exists():
        raise ValueError("Specify at least two repetitions and a new output directory")
    refs, hashes, provenance = verify_lock()
    os.environ["MUNSEO_TESSDATA"] = str(ROOT / "assets/tessdata")
    os.environ["OMP_THREAD_LIMIT"] = "1"
    os.environ["OMP_NUM_THREADS"] = "1"
    import torch
    from experiments.selective.policy import Reader
    torch.set_num_threads(1)
    readers = {arm: Reader(arm) for arm in ARMS}
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="selective-", dir=output.parent))
    try:
        raw = stage / "predictions.jsonl.gz"
        capture(refs, hashes, repeats, raw, readers)
        if verify_lock() != (refs, hashes, provenance):
            raise ValueError("Lock or test input changed during inference")
        report = from_log(raw, refs, hashes, repeats)
        save(stage / "summary.json", report)
        metadata = {**provenance, "run_head": git("rev-parse", "HEAD").decode().strip(), "repeats": repeats,
                    "pages": len(refs), "matched_page_arm_repeats": len(refs)*len(ARMS)*repeats,
                    "input_sha256_by_page": hashes, "raw_sha256": digest(raw), "summary_sha256": digest(stage / "summary.json"),
                    "timing_scope": "sequential, preloaded readers, fresh PNG open/decode, full OCR and prediction, no shared OCR",
                    "runtime": {"python": platform.python_version(), "platform": platform.platform(),
                                "tesseract": subprocess.check_output(["tesseract", "--version"], text=True).splitlines()[0],
                                "packages": {p: version(p) for p in ("torch", "onnxruntime", "pillow", "numpy")},
                                "threads": {k: os.environ.get(k) for k in ("OMP_NUM_THREADS", "OMP_THREAD_LIMIT", "OPENBLAS_NUM_THREADS")}}}
        save(stage / "run.json", metadata)
        stage.rename(output)
    except BaseException:
        print(f"Incomplete first-run evidence retained at {stage}", flush=True)
        raise


def verify(output):
    refs, hashes, provenance = verify_lock()
    metadata = json.loads((output / "run.json").read_bytes())
    if not all(metadata[k] == v for k, v in provenance.items()) or metadata["input_sha256_by_page"] != hashes:
        raise ValueError("Run provenance differs from frozen test")
    raw = output / "predictions.jsonl.gz"
    summary = output / "summary.json"
    if digest(raw) != metadata["raw_sha256"] or digest(summary) != metadata["summary_sha256"]:
        raise ValueError("Result hash differs from run record")
    recomputed = from_log(raw, refs, hashes, metadata["repeats"])
    if recomputed != json.loads(summary.read_bytes()):
        raise ValueError("Independent scoring differs from recorded summary")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("run", "verify"))
    parser.add_argument("--repeats", type=int, default=2, help="Fresh OCR repetitions for run")
    parser.add_argument("--output", type=Path, default=DEFAULT_RESULTS)
    args = parser.parse_args()
    if args.phase == "run":
        run(args.output, args.repeats)
    verify(args.output)
    print(f"Verified frozen results in {args.output}")


if __name__ == "__main__":
    main()
