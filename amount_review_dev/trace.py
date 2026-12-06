"""Run fresh OCR and compare both PyTorch decisions for one validation image."""
import argparse
import json

import torch

from doclab.learned_kie_data import ocr_page
from doclab.model import LayoutPredictor
from .model import AmountReviewHead
from .run import DIM, LOCAL, ROOT, decision_scores, encode, original_ranker, positives, read_json


def trace(reference):
    head = AmountReviewHead(DIM)
    head.load_state_dict(torch.load(LOCAL / "head.pt", map_location="cpu", weights_only=True))
    page = encode(original_ranker(), ocr_page(reference, LayoutPredictor("onnx")))
    cutoff = read_json(ROOT / "models/kie_config.json")["thresholds"]["amount"]
    with torch.inference_mode():
        baseline = decision_scores(page, None, cutoff)
        personal = decision_scores(page, head.eval(), cutoff)

    candidates = []
    for i, proposal in enumerate(page.proposals, start=1):
        row = page.rows[proposal.row]
        candidates.append(dict(value=proposal.value, ocr=row["text"], box=row["box"],
                               baseline_score=baseline[i].item(), personal_score=personal[i].item()))

    def decision(scores):
        index = int(scores.argmax())
        return candidates[index - 1] if index else None

    return dict(document=reference["id"], image=reference["image"], hold_score=0,
                baseline=decision(baseline), personal=decision(personal), candidates=candidates,
                gold_amount=reference["fields"]["amount"],
                gold_rows=[r for r in reference["regions"] if r.get("field") == "amount"],
                supported_gold_present=bool(positives(page, reference)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", default="val-receipt-010")
    args = parser.parse_args()
    refs = read_json(ROOT / "data/manifest.json")
    ref = next((d for d in refs if d["id"] == args.case and d["split"] == "val"), None)
    if ref is None:
        parser.error("Choose a validation image ID from data/manifest.json.")
    if not (LOCAL / "head.pt").is_file():
        parser.error("Run python -m amount_review_dev.run train first.")
    torch.set_num_threads(1)
    result = trace(ref)
    output = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    path = LOCAL / (ref["id"] + ".json")
    path.write_text(output, encoding="utf-8")
    print(output, end="")
    print(path)
