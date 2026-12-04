"""Seal, run and replay the predeclared CPU-only paired reread ablation."""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import io
import itertools
import json
import os
from pathlib import Path
import platform
import subprocess
import tempfile
from time import perf_counter_ns

from PIL import Image
import numpy as np

from experiments.selective import evaluate as historical

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = "d16a879e83f119cd066ff5a21491909ba786c779"
STUDY = "experiments/reread_ablation"
OLD = "experiments/selective"
ARMS = {"exploratory": ("native_only", "selective"),
        "confirmatory": ("native_only", "selective", "revised")}
REPEATS = 2
FIELDS, STATES = historical.FIELDS, historical.STATES
GOLD = {"exploratory": "fields", "confirmatory": "gold"}
SOURCES = ["assets/tessdata/kor.traineddata", "models/layout.onnx", "models/kie_ranker.onnx",
           "models/kie_config.json", "doclab/__init__.py", "doclab/forms.py", "doclab/learned_kie.py",
           "doclab/model.py", "doclab/pipeline.py", "experiments/columns/infer.py",
           f"{OLD}/policy.py", f"{OLD}/evaluate.py", f"{OLD}/requirements.txt",
           f"{STUDY}/methods.py", f"{STUDY}/evaluate.py", f"{STUDY}/protocol.md",
           "tests/test_reread_ablation_evaluate.py"]
RAW, SUMMARY, FIELDS_CSV = "predictions.jsonl.gz", "summary.json", "fields.csv"


def corpus(suite):
    return ROOT / (OLD if suite == "exploratory" else STUDY) / "corpus"


def lock_path(suite):
    return HERE / f"{suite}-freeze.json"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def rel(path):
    return path.resolve().relative_to(ROOT).as_posix()


def locked_paths(suite, snapshot=None):
    manifest = corpus(suite) / "test.json"
    refs = json.loads(manifest.read_bytes())
    paths = set(SOURCES) | {rel(manifest)}
    for ref in refs:
        path = (corpus(suite) / ref["image"]).resolve()
        path.relative_to(corpus(suite))
        paths.add(rel(path))
    if suite == "exploratory":
        paths.update(f"{OLD}/{p}" for p in ("freeze.json", "results/predictions.jsonl.gz", "results/run.json"))
    else:
        # Include the corpus provenance, design and generator in addition to every page.
        # Inventory belongs to the sealed commit. Subsequent reporting scripts and
        # additional tests can be tracked without changing the original replay.
        tracked = git("ls-tree", "-rz", "--name-only", snapshot or "HEAD", "--",
                      STUDY, "tests").decode().split("\0")
        paths.update(p for p in tracked if p.startswith(f"{STUDY}/corpus/") or
                     p.startswith(STUDY + "/") and p.endswith(".py") or
                     p.startswith("tests/test_reread_ablation") and p.endswith(".py"))
    return sorted(paths)


def seal(suite):
    paths = locked_paths(suite)
    git("merge-base", "--is-ancestor", BASE, "HEAD")
    if git("status", "--porcelain", "--", *paths):
        raise ValueError("Commit all study inputs before sealing")
    versions = {"policy": f"{STUDY}/methods.py", "evaluator": f"{STUDY}/evaluate.py",
                "protocol": f"{STUDY}/protocol.md", "corpus": rel(corpus(suite) / "test.json")}
    commits = {k: git("log", "-1", "--format=%H", "--", v).decode().strip() for k, v in versions.items()}
    frozen = {"suite": suite, "base": BASE, "inputs_commit": git("rev-parse", "HEAD").decode().strip(),
              "commits": commits, "files": {p: historical.digest(ROOT / p) for p in paths}}
    with lock_path(suite).open("x", encoding="utf8") as stream:
        json.dump(frozen, stream, indent=2, sort_keys=True)
        stream.write("\n")


def checked_inputs(suite):
    path = lock_path(suite)
    if git("show", f"HEAD:{rel(path)}") != path.read_bytes():
        raise ValueError("The freeze must match committed HEAD")
    lock = json.loads(path.read_bytes())
    git("merge-base", "--is-ancestor", BASE, lock["inputs_commit"])
    git("merge-base", "--is-ancestor", lock["inputs_commit"], "HEAD")
    if lock["suite"] != suite or lock["base"] != BASE:
        raise ValueError("Wrong suite or base")
    files = lock["files"]
    if set(locked_paths(suite, lock["inputs_commit"])) != set(files):
        raise ValueError("Unexpected locked input inventory")
    # The tree must have exactly these bytes at the pre-run commit and on disk.
    git("diff", "--quiet", lock["inputs_commit"], "--", *files)
    for p, sha in files.items():
        if historical.digest(ROOT / p) != sha:
            raise ValueError(f"Frozen input changed: {p}")
    if suite == "exploratory":
        historical.verify_lock()
        if git("diff", "--name-only", BASE, "--", f"{OLD}/results", f"{OLD}/freeze.json"):
            raise ValueError("Historical reference or freeze differs from base")
    raw_refs = json.loads((corpus(suite) / "test.json").read_bytes())
    refs = [{**r, "fields": r[GOLD[suite]]} for r in raw_refs]
    historical.validate_refs(refs)
    views = defaultdict(set)
    hashes = {}
    for r in refs:
        hashes[r["id"]] = files[rel(corpus(suite) / r["image"])]
        views[r["document"]].add(r["quality"])
    if len(set(hashes.values())) != len(refs) or any(len(v) != 2 for v in views.values()):
        raise ValueError("Each transaction needs two distinct views and all PNGs must be unique")
    return refs, hashes, {"freeze_sha256": historical.digest(path), "inputs_commit": lock["inputs_commit"],
                          "commits": lock["commits"]}


def schedule(refs, arms):
    for repeat in range(1, REPEATS + 1):
        for i, ref in enumerate(refs):
            offset = (i + repeat - 1) % len(arms)
            for position, arm in enumerate(arms[offset:] + arms[:offset]):
                yield repeat, ref, position, arm


def capture(path, refs, hashes, suite, readers):
    with gzip.open(path, "wb") as stream:
        for repeat, ref, position, arm in schedule(refs, ARMS[suite]):
            start = perf_counter_ns()
            payload = (corpus(suite) / ref["image"]).read_bytes()
            with Image.open(io.BytesIO(payload)) as source:
                if source.format != "PNG":
                    raise ValueError("Expected PNG")
                with source.convert("RGB") as pixels:
                    prediction = readers[arm].predict(pixels)
            elapsed = perf_counter_ns() - start
            if hashlib.sha256(payload).hexdigest() != hashes[ref["id"]]:
                raise ValueError("Decoded bytes differ from lock")
            row = {k: ref[k] for k in historical.IDENTITY}
            row.update(repeat=repeat, position=position, arm=arm, image_sha256=hashes[ref["id"]],
                       elapsed_ns=elapsed, prediction=prediction)
            stream.write(historical.json_bytes(row))
            if position == len(ARMS[suite]) - 1:
                print(f"{suite}, pass {repeat}, {ref['id']}", flush=True)


def observations(refs, hashes, arms, rows):
    outputs, times = {}, defaultdict(list)
    for planned, row in itertools.zip_longest(schedule(refs, arms), rows):
        if planned is None or row is None:
            raise ValueError("Incomplete or extra run observations")
        repeat, ref, position, arm = planned
        identity = {k: ref[k] for k in historical.IDENTITY}
        expected = dict(identity, repeat=repeat, position=position, arm=arm, image_sha256=hashes[ref["id"]])
        if any(row[k] != value for k, value in expected.items()):
            raise ValueError("Mismatched observation, order, repeat or input hash")
        elapsed = row["elapsed_ns"]
        output = row["prediction"]
        historical.validate_prediction(output)
        if type(elapsed) is not int or elapsed <= 0:
            raise ValueError("Nonpositive or noninteger latency")
        if arm == "native_only" and output["audit"]["crop_ocr_calls"] != 0:
            raise ValueError("Native control invoked crop OCR")
        pair = ref["id"], arm
        if outputs.setdefault(pair, output) != output:
            raise ValueError(f"Nondeterministic prediction or audit: {pair}")
        times[pair].append(elapsed / 1e6)
    return outputs, times


def arm_diagnostics(pages, arm):
    result = historical.tally(pages, arm)
    result["crop_ocr_calls"] = sum(p["arms"][arm]["calls"] for p in pages)
    result["field_reasons"] = {f: dict(Counter(p["arms"][arm]["reasons"][f] for p in pages)) for f in FIELDS}
    return result


def compare(pages, old, new):
    transitions = {f: {s: dict.fromkeys(STATES, 0) for s in STATES} for f in (*FIELDS, "all_fields")}
    changed = Counter()
    latency = []
    for page in pages:
        source, dest = (page["arms"][arm] for arm in (old, new))
        latency.append(float(np.median(dest["ms"]) - np.median(source["ms"])))
        for f in FIELDS:
            a, b = source["states"][f], dest["states"][f]
            transitions[f][a][b] += 1
            transitions["all_fields"][a][b] += 1
            different = source["values"][f] != dest["values"][f]
            changed["changed_values"] += different
            changed["gained_exact"] += a != "exact" and b == "exact"
            changed["lost_exact"] += a == "exact" and b != "exact"
            changed["introduced_wrong"] += a != "wrong" and b == "wrong"
            changed["removed_wrong"] += a == "wrong" and b != "wrong"
            changed["different_wrong"] += a == b == "wrong" and different
            changed["filled_to_hold"] += source["values"][f] is not None and dest["values"][f] is None
            changed["hold_to_filled"] += source["values"][f] is None and dest["values"][f] is not None
    return {"pages": len(pages), "slots": 3*len(pages), **changed, "transitions": transitions,
            "median_paired_ms": float(np.median(latency))}


def bootstrap(docs, arms):
    """Resample transactions within family, preserving arms, fields and both views."""
    metrics = {"exact_per_slot": ("exact", "slots"), "wrong_per_slot": ("wrong", "slots"),
               "coverage": ("filled", "slots"), "all_three_rate": ("fully_answered_correct", "fully_answerable_pages")}
    rng = np.random.default_rng(historical.SEED)
    samples = np.zeros((historical.DRAWS, len(arms), len(metrics), 2))
    families = defaultdict(list)
    for doc, pages in sorted(docs.items()):
        families[pages[0]["family"]].append([historical.tally(pages, a) for a in arms])
    for family in sorted(families):
        clusters = np.array([[[[t[k] for k in pair] for pair in metrics.values()] for t in d] for d in families[family]])
        indices = rng.integers(len(clusters), size=(historical.DRAWS, len(clusters)))
        for column in indices.T:
            samples += clusters[column]
    result = {}
    for i, j in itertools.combinations(range(len(arms)), 2):
        intervals = {}
        for m, name in enumerate(metrics):
            den = samples[:, i, m, 1]
            valid = den > 0
            delta = samples[:, j, m, 0] - samples[:, i, m, 0]
            intervals[name] = {"interval": np.percentile(delta[valid]/den[valid], [2.5, 97.5]).tolist() if valid.any() else None,
                               "valid_draws": int(valid.sum())}
        result[f"{arms[i]}_to_{arms[j]}"] = intervals
    return {"seed": historical.SEED, "draws": historical.DRAWS, "percentile_95": result,
            "unit": "transactions sampled within family; both views and all arms retained"}


def aggregate(refs, outputs, times, arms):
    groups, docs = defaultdict(list), defaultdict(list)
    for ref in refs:
        page = {k: ref[k] for k in (*historical.IDENTITY, "fields")}
        page["arms"] = {}
        for arm in arms:
            key = ref["id"], arm
            out = outputs[key]
            audit = out["audit"]
            page["arms"][arm] = {
                "values": out["fields"], "states": {f: historical.field_state(ref["fields"][f], out["fields"][f]) for f in FIELDS},
                "ms": times[key], "reread": audit["reread"], "reason": audit["reason"], "calls": audit["crop_ocr_calls"],
                "reasons": {f: audit["fields"][f]["reason"] for f in FIELDS}}
        docs[ref["document"]].append(page)
        for group in ("overall", "family/" + ref["family"], "quality/" + ref["quality"],
                      f"family_quality/{ref['family']}/{ref['quality']}",
                      "selective_reread/" + str(page["arms"]["selective"]["reread"]).lower()):
            groups[group].append(page)
    result = {"groups": {}, "paired": {}, "all_views": {}, "transactions": {}, "bootstrap": bootstrap(docs, arms)}
    for group, pages in groups.items():
        result["groups"][group] = {a: arm_diagnostics(pages, a) for a in arms}
        result["paired"][group] = {f"{a}_to_{b}": compare(pages, a, b) for a,b in itertools.combinations(arms, 2)}
    for doc, pages in docs.items():
        result["transactions"][doc] = {"family": pages[0]["family"],
            "pages": [p["id"] for p in pages],
            "answerable": all(v is not None for v in pages[0]["fields"].values()), "arms": {}}
        for arm in arms:
            states = [s for p in pages for s in p["arms"][arm]["states"].values()]
            result["transactions"][doc]["arms"][arm] = {
                "both_views_all_three": all(s == "exact" for s in states),
                "both_views_all_decisions_correct": all(s in ("exact", "appropriate_null") for s in states)}
    for arm in arms:
        txs = list(result["transactions"].values())
        result["all_views"][arm] = {"transactions": len(txs), "fully_answerable_transactions": sum(t["answerable"] for t in txs),
            **{k: sum(t["arms"][arm][k] for t in txs) for k in ("both_views_all_three", "both_views_all_decisions_correct")}}
    return result


def ledger(refs, outputs, arms):
    """One row per unique page/field. Full evidence alternatives and actual crop boxes are in the JSONL."""
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    keys = ("value", "state", "reason", "evidence_text", "evidence_xyxy", "reread", "crop_calls", "gate")
    writer.writerow(["page", "transaction", "family", "quality", "field", "gold"] + [f"{a}_{k}" for a in arms for k in keys])
    for ref in refs:
        for field in FIELDS:
            gold = ref["fields"][field]
            row = [ref[k] for k in historical.IDENTITY] + [field, gold]
            for arm in arms:
                output = outputs[ref["id"], arm]
                value = output["fields"][field]
                audit = output["audit"]
                idx = output["evidence"][field]
                region = output["regions"][idx] if idx is not None else {}
                if (idx is None) != (value is None):
                    raise ValueError("Field and evidence presence disagree")
                row.extend((value, historical.field_state(gold, value), audit["fields"][field]["reason"],
                            region.get("text"), json.dumps(region["box"]) if region else "",
                            audit["reread"], audit["crop_ocr_calls"], audit["reason"]))
            writer.writerow(row)
    return stream.getvalue().encode("utf-8-sig")


def historical_parity(refs, hashes, outputs):
    history = ROOT / OLD / "results"
    run = json.loads((history / "run.json").read_bytes())
    if historical.digest(history / RAW) != run["raw_sha256"] or hashes != run["input_sha256_by_page"]:
        raise ValueError("Historical raw log or test bytes differ")
    seen = set()
    with gzip.open(history / RAW, "rt", encoding="utf8") as stream:
        for line in stream:
            row = json.loads(line)
            if row["arm"] != "selective":
                continue
            page, repeat = row["id"], row["repeat"]
            key = page, repeat
            out = outputs[page, "selective"]
            if key in seen or row["image_sha256"] != hashes[page] or any(
                    row["prediction"][k] != out[k] for k in ("fields", "audit")):
                raise ValueError(f"Historical selective field/audit parity failed: {key}")
            seen.add(key)
    if seen != {(r["id"], n) for r in refs for n in range(1, run["repeats"] + 1)}:
        raise ValueError("Incomplete historical coverage")
    return {"unique_pages": len(refs), "historical_observations": len(seen), "fields_equal": True,
            "audits_equal": True, "historical_raw_sha256": run["raw_sha256"]}


def replay(path, suite, refs, hashes):
    arms = ARMS[suite]
    with gzip.open(path, "rt", encoding="utf8") as stream:
        outputs, times = observations(refs, hashes, arms, (json.loads(line) for line in stream))
    summary = aggregate(refs, outputs, times, arms)
    if suite == "exploratory":
        summary["historical_parity"] = historical_parity(refs, hashes, outputs)
    return summary, ledger(refs, outputs, arms)


def run(suite, output):
    if output.exists():
        raise ValueError(f"Output already exists: {output}")
    refs, hashes, prov = checked_inputs(suite)
    from experiments.reread_ablation.methods import make_reader
    os.environ["MUNSEO_TESSDATA"] = str(ROOT / "assets/tessdata")
    os.environ["OMP_THREAD_LIMIT"] = "1"
    os.environ["OMP_NUM_THREADS"] = "1"
    readers = {a: make_reader(a) for a in ARMS[suite]}
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{suite}-", dir=output.parent))
    print(f"Capturing fresh observations to {stage}", flush=True)
    capture(stage / RAW, refs, hashes, suite, readers)
    if checked_inputs(suite) != (refs, hashes, prov):
        raise ValueError("Inputs changed during run")
    summary, fields = replay(stage / RAW, suite, refs, hashes)
    historical.save(stage / SUMMARY, summary)
    (stage / FIELDS_CSV).write_bytes(fields)
    runtime = {"python": platform.python_version(), "platform": platform.platform(),
               "tesseract": subprocess.check_output(["tesseract", "--version"], text=True).splitlines()[0],
               "packages": {p: historical.version(p) for p in ("pillow", "numpy", "onnxruntime")},
               "threads": {k: os.environ.get(k) for k in ("OMP_THREAD_LIMIT", "OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS")}}
    historical.save(stage / "run.json", {**prov, "suite": suite, "run_head": git("rev-parse", "HEAD").decode().strip(),
        "arms": ARMS[suite], "repeats": REPEATS, "pages": len(refs), "timed_observations": len(refs)*REPEATS*len(ARMS[suite]),
        "runtime": runtime, "image_sha256_by_page": hashes,
        "latency": "sequential preloaded CPU readers, fresh read/decode/predict per arm; paired delta is median of within-page differences in repeat medians",
        "files": {k: historical.digest(stage / k) for k in (RAW, SUMMARY, FIELDS_CSV)}})
    stage.rename(output)


def verify(suite, output):
    refs, hashes, prov = checked_inputs(suite)
    meta = json.loads((output / "run.json").read_bytes())
    expected = {**prov, "suite": suite, "image_sha256_by_page": hashes, "arms": list(ARMS[suite]),
                "repeats": REPEATS, "pages": len(refs), "timed_observations": REPEATS*len(ARMS[suite])*len(refs)}
    if any(meta[k] != v for k, v in expected.items()):
        raise ValueError("Run provenance differs from lock")
    if git("show", f"{meta['run_head']}:{rel(lock_path(suite))}") != lock_path(suite).read_bytes():
        raise ValueError("Recorded run commit does not contain this freeze")
    if meta["files"] != {k: historical.digest(output / k) for k in (RAW, SUMMARY, FIELDS_CSV)}:
        raise ValueError("Result digest mismatch")
    summary, fields = replay(output / RAW, suite, refs, hashes)
    if summary != json.loads((output / SUMMARY).read_bytes()) or fields != (output / FIELDS_CSV).read_bytes():
        raise ValueError("Replayed results differ")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("seal", "check", "run", "verify"))
    parser.add_argument("suite", choices=ARMS)
    parser.add_argument("--output", type=Path, help="New or existing result directory for this suite")
    args = parser.parse_args()
    output = args.output or HERE / "results" / args.suite
    if args.phase == "seal":
        seal(args.suite)
        print(f"Commit {lock_path(args.suite)} before OCR")
    elif args.phase == "check":
        refs, _, prov = checked_inputs(args.suite)
        print(f"Locked inputs verified for {len(refs)} pages: {prov}")
    else:
        if args.phase == "run":
            run(args.suite, output)
        verify(args.suite, output)
        print(f"Verified {args.suite} results in {output}")


if __name__ == "__main__":
    main()
