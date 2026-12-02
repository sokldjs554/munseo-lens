"""Independently score locked image-level predictions and transaction-paired contrasts."""
import argparse
from collections import Counter, defaultdict
from itertools import combinations
import json
from pathlib import Path

import numpy as np

from doclab.metrics import FIELDS, ROLES, counts, summarize
from experiments.columns.data import CORPUS, HERE, ROOT, digest, load_split

METHODS = ("baseline", "data", "columns", "both")
STATES = ("exact", "wrong", "held")
CONTRASTS = {
    "data_minus_baseline": (-1, 1, 0, 0),
    "columns_minus_baseline": (-1, 0, 1, 0),
    "columns_minus_data": (0, -1, 1, 0),
    "both_minus_baseline": (-1, 0, 0, 1),
    "both_minus_data": (0, -1, 0, 1),
    "both_minus_columns": (0, 0, -1, 1),
    "data_main": (-0.5, 0.5, -0.5, 0.5),
    "columns_main": (-0.5, -0.5, 0.5, 0.5),
    "interaction": (1, -1, -1, 1),
}
PROTOCOL_SHA = "f707f52c00072c30cc7d7a77eb52c4ccebe649626cca6b923264f665e3bbc225"
UNSEEN = ROOT / "experiments/unseen_forms"


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf8")


def by_id(rows):
    indexed = {row["id"]: row for row in rows}
    if len(indexed) != len(rows):
        raise ValueError("Duplicate page ID")
    return indexed


def checked_hash(path, expected):
    if digest(path) != expected:
        raise ValueError(f"Checksum mismatch: {path}")


def references(dataset):
    lock = read(CORPUS / "input-lock.json")
    if dataset == "test":
        checked_hash(CORPUS / "test.json", lock["manifest_sha256"]["test"])
        return load_split("test"), CORPUS, lock["image_sha256"]
    if dataset == "regression":
        path = ROOT / "data/manifest.json"
        checked_hash(path, lock["legacy_manifest_sha256"]["legacy"])
        return [r for r in read(path) if r["split"] == "test"], ROOT, {}
    path = UNSEEN / "manifest.json"
    checked_hash(path, lock["legacy_manifest_sha256"]["discovery_suite"])
    return [by_id(read(path))["new-settlement-01-clean"]], UNSEEN, {}


def buckets(ref):
    return ("overall", f"columns/{ref['columns']}", f"family/{ref['template']}",
            f"quality/{ref['quality']}", f"family_quality/{ref['template']}/{ref['quality']}")


def field_state(expected, value):
    if value is None:
        return "held"
    return "exact" if value == expected else "wrong"


def validate_outputs(ref, outputs):
    if set(outputs) != set(METHODS):
        raise ValueError(f"Unexpected methods on {ref['id']}")
    if set(ref["fields"]) != set(FIELDS) or not all(isinstance(v, str) for v in ref["fields"].values()):
        raise ValueError(f"Incomplete or untyped gold fields on {ref['id']}")
    for name, output in outputs.items():
        if (output["width"], output["height"]) != (ref["width"], ref["height"]):
            raise ValueError(f"Dimensions differ on {ref['id']} {name}")
        if set(output["fields"]) != set(FIELDS) or set(output["evidence"]) != set(FIELDS):
            raise ValueError(f"Missing field or evidence on {ref['id']} {name}")
        for field in FIELDS:
            value, index = output["fields"][field], output["evidence"][field]
            if value is not None and not isinstance(value, str):
                raise ValueError(f"Non-string prediction on {ref['id']} {name} {field}")
            if index is not None and (type(index) is not int or not 0 <= index < len(output["regions"])):
                raise ValueError(f"Invalid evidence on {ref['id']} {name} {field}")
        for region in output["regions"]:
            if region["role"] not in ROLES:
                raise ValueError(f"Unknown layout role on {ref['id']} {name}")
    for before, after in (("baseline", "data"), ("columns", "both")):
        if outputs[before]["regions"] != outputs[after]["regions"]:
            raise ValueError(f"Changing ranker changed input rows on {ref['id']}")


def empty_field_states():
    return {f: dict.fromkeys(STATES, 0) for f in FIELDS}


def transition_table(pages):
    result = {}
    for first, second in combinations(METHODS, 2):
        matrix = {field: {start: dict.fromkeys(STATES, 0) for start in STATES} for field in FIELDS}
        for page in pages:
            for field in FIELDS:
                old = page["methods"][first]["states"][field]
                new = page["methods"][second]["states"][field]
                matrix[field][old][new] += 1
        result[f"{first}_to_{second}"] = matrix
    return result


def paired(pages, resamples=10000, seed=73121):
    """Count all field slots, retaining paired quality views even for unequal cluster sizes."""
    families = defaultdict(lambda: defaultdict(list))
    for page in pages:
        families[page["template"]][page["document"]].append(page)
    rng = np.random.default_rng(seed)
    sampled_scores = np.zeros((resamples, len(METHODS)))
    sampled_slots = np.zeros(resamples)
    observed_scores, observed_slots = [], []
    for template in sorted(families):
        clusters = families[template]
        totals = []
        sizes = []
        for transaction in sorted(clusters):
            views = clusters[transaction]
            totals.append([sum(p["methods"][m]["correct"] for p in views) for m in METHODS])
            sizes.append(len(FIELDS) * len(views))
        sample = rng.integers(len(totals), size=(resamples, len(totals)))
        sampled_scores += np.asarray(totals)[sample].sum(axis=1)
        sampled_slots += np.asarray(sizes)[sample].sum(axis=1)
        observed_scores.extend(totals)
        observed_slots.extend(sizes)
    effects = {}
    for name, weights in CONTRASTS.items():
        changes = np.asarray(observed_scores) @ weights
        draws = (sampled_scores @ weights) / sampled_slots
        effects[name] = {
            "delta": float(sum(changes) / sum(observed_slots)),
            "ci95": np.percentile(draws, (2.5, 97.5)).tolist(),
            "transactions": {"improved": int(sum(changes > 0)), "tied": int(sum(changes == 0)),
                             "declined": int(sum(changes < 0))},
        }
    return effects


def score(refs, preds):
    ref_index, pred_index = by_id(refs), by_id(preds)
    if set(ref_index) != set(pred_index) or not refs:
        raise ValueError("Reference/prediction coverage differs or is empty")
    totals = defaultdict(lambda: defaultdict(Counter))
    states = defaultdict(lambda: defaultdict(empty_field_states))
    pages, failures = [], []
    for ref in refs:
        doc_id = ref["id"]
        outputs = pred_index[doc_id]["outputs"]
        validate_outputs(ref, outputs)
        page = {k: ref[k] for k in ("id", "document", "template", "quality", "columns", "fields")}
        page["methods"] = {}
        for method, output in outputs.items():
            metrics = counts(ref, output)
            errors = {f: field_state(ref["fields"][f], output["fields"][f]) for f in FIELDS}
            page["methods"][method] = {"states": errors, "correct": sum(metrics[f] for f in FIELDS),
                                       "all_exact": bool(metrics["whole_document_exact"])}
            for group in buckets(ref):
                totals[group][method].update(metrics)
                for field, state in errors.items():
                    states[group][method][field][state] += 1
            for field, state in errors.items():
                if state == "exact":
                    continue
                index = output["evidence"][field]
                evidence = None
                if index is not None:
                    row = output["regions"][index]
                    evidence = {"index": index, "text": row["text"], "role": row["role"], "box": row["box"]}
                failures.append({"id": doc_id, "method": method, "field": field, "state": state,
                                 "expected": ref["fields"][field], "returned": output["fields"][field],
                                 "source": output.get("field_sources", {}).get(field), "evidence": evidence,
                                 "warnings": output.get("warnings", [])})
        pages.append(page)
    groups = {}
    for group in totals:
        groups[group] = {}
        for m in METHODS:
            groups[group][m] = dict(summarize(totals[group][m]), states=states[group][m])
    return groups, pages, failures


def compare_replay(dataset, preds):
    expected = {}
    if dataset == "discovery":
        path = UNSEEN / "predictions.json"
        checked_hash(path, "c19d4972a032ada4d4921fabd5755769e9847d3315dd75db12cbcd71ceff046f")
        for row in read(path):
            expected[row["id"]] = row["outputs"]["current"]
        comparable = ("fields", "regions", "evidence", "field_sources", "span_evidence", "warnings")
        sources = [path]
    else:
        fields_path = ROOT / "experiments/learned_kie/predictions.json"
        regions_path = ROOT / "experiments/predictions.json"
        checked_hash(fields_path, "e43dc6c74d5e8d6adbd4ba7dfd0df38054d47e67e3ebbb0447930d0f7fbbf1b6")
        checked_hash(regions_path, "2e4ca60b5aed5e00525cd94fc962d4ab1d277dab046b26bac981e65676b6a65e")
        rows = by_id(read(regions_path))
        for r in read(fields_path):
            expected[r["id"]] = {"fields": r["outputs"]["v1_fill_missing_with_neural"],
                                 "regions": rows[r["id"]]["runs"]["onnx"]["regions"]}
        comparable = ("fields", "regions")
        sources = [fields_path, regions_path]
    return {
        "pages": len(preds),
        "archive_sha256": {str(p.relative_to(ROOT)): digest(p) for p in sources},
        "equal_pages": {key: sum(row["outputs"]["baseline"][key] == expected[row["id"]][key]
                                 for row in preds) for key in comparable},
        "mismatched_ids": {key: [row["id"] for row in preds
                                 if row["outputs"]["baseline"][key] != expected[row["id"]][key]]
                           for key in comparable},
    }


def evaluate(dataset):
    root = HERE / "results" if dataset == "test" else HERE / "results" / dataset
    root.mkdir(parents=True, exist_ok=True)
    checked_hash(HERE / "protocol.json", PROTOCOL_SHA)
    refs, image_dir, locks = references(dataset)
    path = HERE / "runs" / (dataset + ".json")
    preds = read(path)
    ids = by_id(preds)
    for ref in refs:
        ref.setdefault("document", ref["id"])
        ref.setdefault("columns", 2 if dataset == "discovery" else 1)
        actual_sha = digest(image_dir / ref["image"])
        if ids[ref["id"]]["image_sha256"] != actual_sha or (locks and locks[ref["image"]] != actual_sha):
            raise ValueError(f"Page hash mismatch: {ref['id']}")
    groups, pages, failures = score(refs, preds)
    summary = {"dataset": dataset, "protocol_sha256": PROTOCOL_SHA, "predictions_sha256": digest(path),
               "groups": groups, "transitions": transition_table(pages)}
    if dataset == "test":
        summary["paired"] = paired(pages)
        summary["paired_by_columns"] = {}
        summary["transitions_by_columns"] = {}
        for width in sorted({p["columns"] for p in pages}):
            subset = [p for p in pages if p["columns"] == width]
            summary["paired_by_columns"][str(width)] = paired(subset)
            summary["transitions_by_columns"][str(width)] = transition_table(subset)
    else:
        summary["archived_baseline"] = compare_replay(dataset, preds)
    save(root / "summary.json", summary)
    save(root / "pages.json", pages)
    save(root / "failures.json", failures)
    return summary


def score_timing():
    """Verify complete repeated observations, then disaggregate latency by page structure."""
    path = HERE / "runs/timing.json"
    log = read(path)
    refs = by_id(load_split("test"))
    expected = {(i, arm, repeat) for i in refs for arm in METHODS
                for repeat in range(1, log["repetitions"] + 1)}
    keys = [(s["document"], s["arm"], s["repeat"]) for s in log["samples"]]
    if set(keys) != expected or len(keys) != len(expected) or len(keys) != log["fresh_exact_matches"]:
        raise ValueError("Incomplete or duplicate timed inferences")
    observations = defaultdict(lambda: defaultdict(list))
    for s in log["samples"]:
        if not 0 < s["ms"] < float("inf"):
            raise ValueError("Invalid latency observation")
        for group in ("overall", f"columns/{refs[s['document']]['columns']}"):
            observations[group][s["arm"]].append(s["ms"])
    periods = {}
    for group, arms in observations.items():
        periods[group] = {}
        for arm, samples in arms.items():
            p50, p95 = np.percentile(samples, (50, 95)).tolist()
            periods[group][arm] = {"n": len(samples), "p50_ms": p50, "p95_ms": p95}
    if periods["overall"] != log["summary"]:
        raise ValueError("Timing summary disagrees with raw observations")
    save(HERE / "results/timing.json", {
        "source_sha256": digest(path), "scope": log["scope"], "runtime": log["runtime"],
        "repetitions": log["repetitions"], "fresh_exact_matches": len(expected), "groups": periods,
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", choices=("discovery", "test", "regression", "all"), default="all")
    parser.add_argument("--timing", action="store_true", help="Also score the completed timing log.")
    args = parser.parse_args()
    choice = args.dataset
    if args.timing:
        score_timing()
    for dataset in ("discovery", "test", "regression") if choice == "all" else (choice,):
        summary = evaluate(dataset)
        print(dataset, {m: summary["groups"]["overall"][m]["kie_em"] for m in METHODS})


if __name__ == "__main__":
    main()
