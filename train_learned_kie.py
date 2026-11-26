"""Fit a candidate ranker on synthetic train/val, freeze weights, then score the existing test OCR."""
import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

import numpy as np
import torch
from torch import nn

from doclab.learned_kie import CLASSES, DIM, FIELDS, ROOT, LearnedKIE, candidates, features, select
from doclab.learned_kie_data import augment, prepare
from doclab.metrics import iou
from doclab.pipeline import extract_fields

OUT = ROOT / "experiments/learned_kie"
SEED = 37
STEPS = 200


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Ranker(nn.Module):
    def __init__(self):
        super().__init__()
        self.layers = nn.Sequential(nn.Linear(DIM, 64), nn.ReLU(), nn.Linear(64, 24),
                                    nn.ReLU(), nn.Linear(24, len(CLASSES)))

    def forward(self, features):
        return self.layers(features)


@dataclass
class Page:
    record: dict
    proposals: list
    x: np.ndarray
    y: np.ndarray


def encode(doc, references=None):
    rows = doc["regions"]
    proposals = candidates(rows)
    labels = []
    for c in proposals:
        same_value = doc["fields"][c.field] == c.value
        if references is None:
            same_region = rows[c.row].get("field") == c.field
        else:
            same_region = any(r["field"] == c.field and iou(r["box"], rows[c.row]["box"]) >= .30
                              for r in references)
        labels.append(FIELDS.index(c.field) if same_value and same_region else 3)
    return Page(doc, proposals, features(rows, doc["width"], doc["height"], proposals), np.array(labels))


def apply_model(model, pages):
    with torch.inference_mode():
        outputs = []
        for page in pages:
            logits = model(torch.from_numpy(page.x)).numpy()
            margins = [float(v[FIELDS.index(c.field)] - v[-1]) for c, v in zip(page.proposals, logits)]
            outputs.append(margins)
    return outputs


def tune_thresholds(val, outputs):
    cutoffs = [-2, 0, 2, 4, 6]
    thresholds, validation = {}, {}
    for field in FIELDS:
        results = []
        for cutoff in cutoffs:
            correct, erroneous_values = 0, 0
            for page, margins in zip(val, outputs):
                fields = select(page.proposals, margins, dict.fromkeys(FIELDS, cutoff))["fields"]
                value = fields[field]
                correct += value == page.record["fields"][field]
                erroneous_values += value is not None and value != page.record["fields"][field]
            results.append((correct, -erroneous_values, -abs(cutoff), cutoff))
        correct, wrong, _, thresholds[field] = max(results)
        validation[field] = {"correct": correct, "wrong_non_null": -wrong}
    return thresholds, validation


def fit(name, pages, val):
    torch.manual_seed(SEED)
    model = Ranker()
    opt = torch.optim.AdamW(model.parameters(), lr=.002, weight_decay=.001)
    x = torch.from_numpy(np.concatenate([p.x for p in pages]))
    y = torch.from_numpy(np.concatenate([p.y for p in pages])).long()
    weights = torch.bincount(y).float().rsqrt()
    rng = torch.Generator().manual_seed(SEED)
    history = []
    best = (-1, -10**9, -10**9)
    for step in range(1, STEPS+1):
        batch = torch.randint(len(y), (256,), generator=rng)
        loss = nn.functional.cross_entropy(model(x[batch]), y[batch], weight=weights)
        opt.zero_grad()
        loss.backward()
        opt.step()
        if step % 20:
            continue
        thresholds, scores = tune_thresholds(val, apply_model(model, val))
        correct = sum(v["correct"] for v in scores.values())
        wrong = sum(v["wrong_non_null"] for v in scores.values())
        history.append({"step": step, "correct_fields": correct, "wrong_non_null": wrong})
        criterion = (correct, -wrong, -step)
        if criterion > best:
            best = criterion
            chosen = {"step": step, "thresholds": thresholds, "per_field": scores}
            state = {k: v.detach().clone() for k,v in model.state_dict().items()}
    model.load_state_dict(state)
    model.eval()
    return model, chosen["thresholds"], {
        "name": name, "train_page_views": len(pages), "train_candidates": len(y),
        "class_counts": dict(zip(CLASSES, torch.bincount(y).tolist())),
        "selection": chosen, "validation_history": history,
    }


def stats(pages, outputs):
    truth = [p.record["fields"] for p in pages]
    per_field = {f: sum(t[f] == o[f] for t, o in zip(truth,outputs)) for f in FIELDS}
    total = len(truth) * len(FIELDS)
    return {"documents": len(pages), "correct": sum(per_field.values()), "total": total,
            "field_em": sum(per_field.values())/total, "per_field_correct": per_field,
            "all_fields_correct": sum(t == o for t,o in zip(truth, outputs)),
            "abstentions": sum(o[f] is None for o in outputs for f in FIELDS)}


def heuristic(page):
    scores = []
    for c in page.proposals:
        row = page.record["regions"][c.row]
        role = "total" if c.field == "amount" else "field"
        scores.append(float(row["role"] == role) + row.get("confidence", 1.)/2)
    return select(page.proposals, scores, dict.fromkeys(FIELDS, -1))


def evaluate(models, configs, tests):
    reference_for = {d["id"]: d for d in tests}
    records = json.loads((ROOT / "experiments/predictions.json").read_text())
    pages, rows = [], []
    outputs = {k: [] for k in ("v1_rules","proposal_role_confidence","neural_no_augmentation",
                                "neural_augmented","v1_fill_missing_with_neural")}
    native = LearnedKIE()
    available = dict.fromkeys(FIELDS, 0)
    for saved in records:
        source = reference_for[saved["id"]]
        pred = saved["runs"]["onnx"]
        page = encode({**source,"regions":pred["regions"]}, source["regions"])
        pages.append(page)
        rules, _, _ = extract_fields(pred["regions"], "improved")
        assert rules == pred["fields"]
        outputs["v1_rules"].append(rules)
        outputs["proposal_role_confidence"].append(heuristic(page)["fields"])
        for name, model in models.items():
            margins = apply_model(model, [page])[0]
            outputs[name].append(select(page.proposals, margins, configs[name])["fields"])
        inferred = native.extract(pred["regions"], page.record["width"], page.record["height"])
        assert inferred["fields"] == outputs["neural_augmented"][-1]
        hybrid = {f: rules[f] if rules[f] is not None else inferred["fields"][f] for f in FIELDS}
        outputs["v1_fill_missing_with_neural"].append(hybrid)
        for f in FIELDS:
            available[f] += any(c.field == f and c.value == source["fields"][f] for c in page.proposals)
        rows.append({"id":source["id"],"quality":source["quality"],"true":source["fields"],
                     "outputs":{k:v[-1] for k,v in outputs.items()}, "neural_evidence":inferred["evidence"]})
    if set(d["id"] for d in rows) != set(reference_for) or len(rows) != len(reference_for):
        raise RuntimeError("Frozen OCR records do not cover the synthetic test split exactly once")
    results = {name:stats(pages, values) for name,values in outputs.items()}
    report = {"split":"synthetic test", "ocr":"frozen v1 ONNX predictions on 48 final pages",
              "exact_value_in_proposals":available, "results":results}
    save(OUT / "results.json", report)
    save(OUT / "predictions.json", rows)
    print(json.dumps(report,ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ocr-cache", type=Path, required=True, help="Private scratch file; created from train/val images")
    args = parser.parse_args()
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    OUT.mkdir(parents=True, exist_ok=True)
    docs = json.loads((ROOT / "data/manifest.json").read_text())
    fitting = [d for d in docs if d["split"] in ("train","val")]
    by_id = {d["id"]:d for d in fitting}
    source = [d for d in fitting if d["split"] == "train"]
    ocr = prepare(fitting, args.ocr_cache)
    transcript = [encode(d) for d in source]
    observed = [encode(d, by_id[d["id"]]["regions"]) for d in ocr if d["split"] == "train"]
    val = [encode(d, by_id[d["id"]]["regions"]) for d in ocr if d["split"] == "val"]
    augmented = [encode(augment(d, view)) for d in source for view in range(4)]
    models, configs, histories = {}, {}, {}
    for name, pages in (("neural_no_augmentation",transcript+observed),
                        ("neural_augmented",transcript+observed+augmented)):
        models[name], configs[name], histories[name] = fit(name, pages, val)
    model = models["neural_augmented"]
    weight = ROOT / "models/kie_ranker.pt"
    exported = ROOT / "models/kie_ranker.onnx"
    config = ROOT / "models/kie_config.json"
    torch.save(model.state_dict(), weight)
    torch.onnx.export(model, (torch.zeros(2,DIM),), str(exported),
                      input_names=["features"], output_names=["logits"], opset_version=17,
                      dynamic_axes={"features":{0:"candidates"},"logits":{0:"candidates"}}, dynamo=False)
    save(config, {"classes": CLASSES, "thresholds": configs["neural_augmented"],
                  "feature_dim":DIM, "normalization":"NFKC; date YYYY-MM-DD; integer KRW; compact Hangul issuer"})
    save(OUT / "freeze.json", {
        "seed":SEED, "steps":STEPS, "train_document_ids":[d["id"] for d in source],
        "validation_document_ids":[p.record["id"] for p in val],
        "selection":"validation exact count, fewer wrong non-null, earliest checkpoint; per-field threshold search",
        "training":histories, "weights_and_config_sha256":{p.name:digest(p) for p in (weight, exported, config)},
        "source_sha256":{f:digest(ROOT/f) for f in ("doclab/learned_kie.py", "doclab/learned_kie_data.py",
                             "train_learned_kie.py")}, "external_data_used":False})
    # Read saved final predictions only after candidates, checkpoint and thresholds are frozen.
    evaluate(models, configs, [d for d in docs if d["split"] == "test"])


if __name__ == "__main__":
    main()
