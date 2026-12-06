"""Codex-authored measurement harness for an applicant-authored amount review head."""
import argparse
from dataclasses import dataclass
import gzip
import json
from pathlib import Path
import random

import torch
from torch import nn

from doclab.learned_kie import CLASSES, DIM, ROOT, candidates, features
from doclab.learned_kie_data import iou, prepare
from train_learned_kie import Ranker

DATA = ROOT / "experiments/reread_ablation"
LOCAL = ROOT / "experiments/selective/local/amount-review"
EXAMPLE = "rr-water_meter-01-clean"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def original_ranker():
    net = Ranker()
    net.load_state_dict(torch.load(ROOT / "models/kie_ranker.pt", map_location="cpu", weights_only=True))
    return net.eval()


@dataclass
class Page:
    x: torch.Tensor
    margin: torch.Tensor
    proposals: list
    rows: list


def encode(net, doc):
    rows = doc["regions"]
    proposals = [c for c in candidates(rows) if c.field == "amount"]
    x = torch.from_numpy(features(rows, doc["width"], doc["height"], proposals))
    with torch.no_grad():
        logits = net(x)
        margin = logits[:, CLASSES.index("amount")] - logits[:, CLASSES.index("other")]
    return Page(x, margin, proposals, rows)


def inspect(net, cutoff, case):
    with gzip.open(DATA / "results/confirmatory/predictions.jsonl.gz", "rt", encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            if row["arm"] == "native_only" and row["repeat"] == 1 and row["id"] == case:
                doc = row["prediction"]
                break
        else:
            raise ValueError(f"Unknown case: {case}")
    page = encode(net, doc)
    print(f"{case} | 저장한 OCR 줄 + 지금 실행한 PyTorch 후보 모델")
    print("선택 규칙 기록:", doc["fields"]["amount"], doc["audit"]["fields"]["amount"]["reason"])
    print("후보 특징 / 클래스 점수:", tuple(page.x.shape), tuple(net(page.x).shape))
    print("저장된 학습형 후보 모델의 금액 기준:", cutoff)
    for i in page.margin.argsort(descending=True):
        c = page.proposals[i]
        print(f"{page.margin[i].item():7.3f}  {c.value:>8}  {page.rows[c.row]['text']}")


def positives(page, doc):
    gold = doc["fields"]["amount"]
    boxes = [r["box"] for r in doc["regions"] if r.get("field") == "amount"]
    return [i for i,c in enumerate(page.proposals) if c.value == gold and
            any(iou(page.rows[c.row]["box"], box) >= .30 for box in boxes)]


def decision_scores(page, head, cutoff):
    # Last choice is "no sufficiently supported candidate", with fixed logit zero.
    scores = page.margin - cutoff
    if head is not None:
        scores = head(page.x, scores)
        if scores.shape != page.margin.shape or not torch.isfinite(scores).all():
            raise ValueError("AmountReviewHead must return one finite score per candidate")
    # Index 0 is hold, so a tie at zero conservatively selects hold for both comparators.
    return torch.cat((scores.new_zeros(1), scores))


def measure(samples, head, cutoff):
    counts = dict(pages=len(samples), candidate_present=0, correct_value_and_evidence=0,
                  wrong_value_or_evidence=0, held=0, filled_on_absent=0, correctly_held_absent=0)
    with torch.no_grad():
        for page, good, absent in samples:
            counts["candidate_present"] += bool(good)
            prediction = decision_scores(page, head, cutoff).argmax().item()
            if prediction == 0:
                counts["held"] += 1
                counts["correctly_held_absent"] += int(absent)
            elif prediction - 1 in good:
                counts["correct_value_and_evidence"] += 1
            else:
                counts["wrong_value_or_evidence"] += 1
                counts["filled_on_absent"] += int(absent)
    return counts


def train_and_validate(net, cutoff):
    from .model import AmountReviewHead
    torch.manual_seed(37)
    head = AmountReviewHead(DIM)
    optimizer = torch.optim.AdamW(head.parameters(), lr=.001)
    refs = [d for d in read_json(ROOT / "data/manifest.json") if d["split"] in ("train","val")]
    ref_by_id = {d["id"]:d for d in refs}
    LOCAL.mkdir(parents=True, exist_ok=True)
    samples = {"train": [], "val": []}
    for doc in prepare(refs, LOCAL / "ocr.json"):
        page = encode(net, doc)
        samples[doc["split"]].append((page, positives(page, ref_by_id[doc["id"]]), doc["fields"]["amount"] is None))
    before = measure(samples["val"], None, cutoff)
    rng = random.Random(37)
    history = []
    for epoch in range(5):
        head.train()
        rng.shuffle(samples["train"])
        losses = []
        received_gradient = False
        for page, good, _ in samples["train"]:
            if not page.proposals:
                continue
            logits = decision_scores(page, head, cutoff)
            targets = [i+1 for i in good] or [0]
            loss = torch.logsumexp(logits, 0) - torch.logsumexp(logits[targets], 0)
            optimizer.zero_grad()
            loss.backward()
            for param in head.parameters():
                if param.grad is not None:
                    if not torch.isfinite(param.grad).all():
                        raise RuntimeError("Nonfinite gradient. Inspect your forward pass.")
                    received_gradient |= bool(param.grad.abs().sum() > 0)
            optimizer.step()
            losses.append(loss.item())
        if not received_gradient:
            raise RuntimeError("No parameter received a nonzero gradient during this epoch.")
        history.append(sum(losses)/len(losses))
    after = measure(samples["val"], head.eval(), cutoff)
    report = dict(split="validation_only", seed=37, epochs=5, baseline=before, personal_head=after, training_loss=history)
    # These cases have already been inspected. They are diagnostic data, not a new test.
    known = []
    manifest = {r["id"]: r for r in read_json(DATA / "corpus/test.json")}
    with gzip.open(DATA / "results/confirmatory/predictions.jsonl.gz", "rt", encoding="utf-8") as stream:
        for line in stream:
            record = json.loads(line)
            if record["repeat"] != 1 or record["arm"] != "native_only":
                continue
            ref = manifest[record["id"]]
            page = encode(net, record["prediction"])
            good = positives(page, {"fields": ref["gold"], "regions": ref["regions"]})
            known.append((page, good, ref["gold"]["amount"] is None))
    report["known_forms_diagnostic_only"] = {"baseline": measure(known, None, cutoff),
                                            "personal_head": measure(known, head, cutoff)}
    torch.save(head.state_dict(), LOCAL / "head.pt")
    (LOCAL / "validation.json").write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(LOCAL / "validation.json")


def review_image(net, cutoff, path):
    from PIL import Image
    from experiments.reread_ablation.methods import make_reader
    from .model import AmountReviewHead

    weights = LOCAL / "head.pt"
    if not weights.exists():
        raise FileNotFoundError("먼저 개인 모델을 구현하고 train으로 가중치를 저장하세요.")
    head = AmountReviewHead(DIM)
    head.load_state_dict(torch.load(weights, map_location="cpu", weights_only=True))
    head.eval()
    with Image.open(path) as image:
        source = make_reader("native_only").predict(image.convert("RGB"))
    page = encode(net, source)
    result = {"existing_amount": source["fields"]["amount"], "suggested_amount": None,
              "evidence": None, "review_candidates": []}
    if page.proposals:
        with torch.inference_mode():
            choices = decision_scores(page, head, cutoff)
        for i in choices[1:].argsort(descending=True)[:3].tolist():
            candidate = page.proposals[i]
            row = page.rows[candidate.row]
            result["review_candidates"].append(dict(value=candidate.value, line=row["text"],
                                                    box=row["box"], score=choices[i+1].item()))
        selected = choices.argmax().item()
        if selected:
            candidate = page.proposals[selected-1]
            row = page.rows[candidate.row]
            result.update(suggested_amount=candidate.value, evidence=dict(line=row["text"], box=row["box"]))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["inspect","train","review"])
    parser.add_argument("--case", default=EXAMPLE)
    parser.add_argument("--image", type=Path, help="Input image for the review command")
    args = parser.parse_args()
    torch.set_num_threads(1)
    ranker = original_ranker()
    cutoff = read_json(ROOT / "models/kie_config.json")["thresholds"]["amount"]
    if args.command == "inspect":
        inspect(ranker, cutoff, args.case)
    elif args.command == "train":
        train_and_validate(ranker, cutoff)
    else:
        if args.image is None:
            parser.error("review requires --image")
        review_image(ranker, cutoff, args.image)
