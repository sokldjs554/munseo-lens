"""Targeted post-hoc challenge of the already frozen copy-purpose issuer rule.

Compare unchanged selective and revised methods on every challenge page. The
primary comparison is issuer value/state within each printed routing condition:
count recovered exact values, new or removed wrong values, lost exact values
and additional holds. Report all three fields, including decisions outside the
issuer field. Identify which rejected candidates made the difference, and
inspect genuine company names as controls. Repeated measurements are timing
and determinism checks. This deliberately enriched set stands on its own.
"""
import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import subprocess
import tempfile
from time import perf_counter_ns

from PIL import Image

from experiments.reread_ablation import evaluate as paired
from experiments.selective import evaluate as historical

HERE = Path(__file__).resolve().parent
CORPUS = HERE / "corpus"
LOCK = HERE / "freeze.json"
ARMS = ("selective", "revised")
FROZEN_POLICY = "f09d749eeec1fe051faea2b34d765fea9266835d"
FROZEN_SCORER = "286439578b673087eea334d12b889f3f94ef1b2b"
RAW = "predictions.jsonl.gz"
RESULTS = ("fields.csv", "summary.json", RAW)


def frozen_inputs(snapshot):
    local = paired.git("ls-tree", "-rz", "--name-only", snapshot, "--", paired.rel(CORPUS),
                       paired.rel(Path(__file__)), paired.rel(HERE / "protocol.md")).decode().split("\0")
    paths = set(filter(None, local))
    paths.update(paired.SOURCES)
    required = (paired.rel(CORPUS / "test.json"), paired.rel(Path(__file__)))
    if any(p not in paths for p in required):
        raise ValueError("Commit the challenge corpus and evaluator before sealing")
    return sorted(paths)


def enforce_shared_versions(paths):
    protected = [p for p in paths if not p.startswith("experiments/copy_challenge/")]
    paired.git("diff", "--quiet", FROZEN_SCORER, "--", *protected)
    paired.git("diff", "--quiet", FROZEN_POLICY, "--", "experiments/reread_ablation/methods.py",
               "experiments/selective/policy.py")


def lock_or_check(seal=False):
    snapshot = paired.git("rev-parse", "HEAD").decode().strip() if seal else json.loads(LOCK.read_bytes())["inputs_commit"]
    paths = frozen_inputs(snapshot)
    enforce_shared_versions(paths)
    paired.git("merge-base", "--is-ancestor", FROZEN_SCORER, snapshot)
    paired.git("merge-base", "--is-ancestor", snapshot, "HEAD")
    paired.git("diff", "--quiet", snapshot, "--", *paths)
    lock = {"inputs_commit": snapshot, "policy_commit": FROZEN_POLICY, "shared_scorer_commit": FROZEN_SCORER,
            "files": {p: historical.digest(paired.ROOT / p) for p in paths}}
    refs = [{**r, "fields": r["gold"]} for r in json.loads((CORPUS / "test.json").read_bytes())]
    historical.validate_refs(refs)
    by_doc = defaultdict(set)
    for r in refs:
        by_doc[r["document"]].add((r["family"], r["condition"], r["quality"]))
    if not by_doc or any(len(v) != 2 or len({(f,c) for f,c,q in v}) != 1 or
                         {q for f,c,q in v} != {"clean", "degraded"} for v in by_doc.values()):
        raise ValueError("Each transaction must have one clean and one degraded view in the same condition")
    cells = Counter((r["family"], r["condition"]) for r in refs)
    conditions = ("routing_with_issuer", "routing_issuer_absent", "embedded_name_control", "similar_suffix_control")
    if len({r["family"] for r in refs}) != 2 or cells != {(f,c):2 for f in {r["family"] for r in refs} for c in conditions}:
        raise ValueError("Incomplete prespecified family and condition design")
    hashes = {}
    for r in refs:
        path = (CORPUS / r["image"]).resolve()
        path.relative_to(CORPUS)
        hashes[r["id"]] = lock["files"][paired.rel(path)]
    if len(set(hashes.values())) != len(refs):
        raise ValueError("Duplicate challenge images")
    if seal:
        with LOCK.open("x", encoding="utf8") as f:
            json.dump(lock, f, indent=2, sort_keys=True)
            f.write("\n")
    elif LOCK.read_bytes() != paired.git("show", f"HEAD:{paired.rel(LOCK)}") or json.loads(LOCK.read_bytes()) != lock:
        raise ValueError("Challenge freeze is uncommitted or mismatched")
    return refs, hashes


def capture(path, refs, hashes):
    os.environ.update(MUNSEO_TESSDATA=str(paired.ROOT / "assets/tessdata"), OMP_NUM_THREADS="1", OMP_THREAD_LIMIT="1")
    from experiments.reread_ablation.methods import make_reader
    readers = {a: make_reader(a) for a in ARMS}
    with gzip.open(path, "wb") as f:
        for repeat, ref, position, arm in paired.schedule(refs, ARMS):
            start = perf_counter_ns()
            payload = (CORPUS / ref["image"]).read_bytes()
            with Image.open(io.BytesIO(payload)) as source:
                if source.format != "PNG":
                    raise ValueError("Expected sealed PNG")
                with source.convert("RGB") as pixels:
                    out = readers[arm].predict(pixels)
            elapsed = perf_counter_ns() - start
            if hashlib.sha256(payload).hexdigest() != hashes[ref["id"]]:
                raise ValueError("Image changed before decode")
            row = {k: ref[k] for k in historical.IDENTITY}
            row.update(arm=arm, repeat=repeat, position=position, prediction=out,
                       elapsed_ns=elapsed, image_sha256=hashes[ref["id"]])
            f.write(historical.json_bytes(row))


def summarize(refs, hashes, raw):
    with gzip.open(raw, "rt", encoding="utf8") as f:
        outputs, times = paired.observations(refs, hashes, ARMS, (json.loads(line) for line in f))
    groups = defaultdict(list)
    for r in refs:
        groups["overall"].append(r)
        groups["condition/" + r["condition"]].append(r)
    summary = {}
    for group, pages in groups.items():
        fields = {}
        for field in paired.FIELDS:
            transitions = {a: dict.fromkeys(paired.STATES, 0) for a in paired.STATES}
            changed = []
            rejected = []
            for r in pages:
                old, new = [outputs[r["id"], arm] for arm in ARMS]
                values = [o["fields"][field] for o in (old, new)]
                a, b = [historical.field_state(r["fields"][field], v) for v in values]
                transitions[a][b] += 1
                if values[0] != values[1]:
                    changed.append(r["id"])
                if any(c["rejected"] == "document_copy_marker" for c in new["audit"]["fields"][field]["candidates"]):
                    rejected.append(r["id"])
            fields[field] = {"transitions": transitions, "exact_gained": sum(t["exact"] for a,t in transitions.items() if a != "exact"),
                "exact_lost": sum(n for b,n in transitions["exact"].items() if b != "exact"),
                "wrong_introduced": sum(t["wrong"] for a,t in transitions.items() if a != "wrong"),
                "wrong_removed": sum(n for b,n in transitions["wrong"].items() if b != "wrong"),
                "new_holds": sum(transitions[a][b] for a in ("exact", "wrong") for b in ("held", "appropriate_null")),
                "changed_value_pages": changed, "revised_marker_rejection_pages": rejected}
        summary[group] = {"pages": len(pages), "transactions": len({r["document"] for r in pages}), "fields": fields,
            "timed_observations": sum(len(times[r["id"],a]) for r in pages for a in ARMS)}
    return summary, paired.ledger(refs, outputs, ARMS)


def run(output):
    if output.exists():
        raise ValueError("Choose a new result directory")
    refs, hashes = lock_or_check()
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".challenge-", dir=output.parent))
    capture(stage / RAW, refs, hashes)
    if (refs, hashes) != lock_or_check():
        raise ValueError("Inputs changed during capture")
    summary, csv = summarize(refs, hashes, stage / RAW)
    historical.save(stage / "summary.json", summary)
    (stage / "fields.csv").write_bytes(csv)
    historical.save(stage / "run.json", {"head": paired.git("rev-parse", "HEAD").decode().strip(),
        "freeze_sha256": historical.digest(LOCK), "image_sha256_by_page": hashes,
        "timed_observations": len(refs)*len(ARMS)*paired.REPEATS, "repeats": paired.REPEATS,
        "arms": ARMS, "python": platform.python_version(), "packages": {p: historical.version(p) for p in ("onnxruntime", "numpy", "pillow")},
        "tesseract": subprocess.check_output(["tesseract", "--version"], text=True).splitlines()[0],
        "files": {p: historical.digest(stage / p) for p in RESULTS}})
    stage.rename(output)


def verify(output):
    refs, hashes = lock_or_check()
    meta = json.loads((output / "run.json").read_bytes())
    if paired.git("show", f"{meta['head']}:{paired.rel(LOCK)}") != LOCK.read_bytes():
        raise ValueError("Freeze differs from the run commit")
    if (historical.digest(LOCK) != meta["freeze_sha256"] or hashes != meta["image_sha256_by_page"]
            or meta["files"] != {p: historical.digest(output / p) for p in RESULTS}
            or meta["arms"] != list(ARMS) or meta["repeats"] != paired.REPEATS
            or meta["timed_observations"] != len(refs)*len(ARMS)*paired.REPEATS):
        raise ValueError("Recorded observations or digests differ")
    summary, csv = summarize(refs, hashes, output / RAW)
    if summary != json.loads((output / "summary.json").read_bytes()) or csv != (output / "fields.csv").read_bytes():
        raise ValueError("Replayed summary or ledger differs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("seal", "run", "verify"))
    parser.add_argument("--output", type=Path, default=HERE / "results")
    args = parser.parse_args()
    if args.phase == "seal":
        lock_or_check(seal=True)
        print("Commit freeze.json before inference")
    else:
        if args.phase == "run":
            run(args.output)
        verify(args.output)
        print("Verified copy challenge")
