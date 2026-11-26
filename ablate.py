"""Cross the two trained role classifiers with both KIE parsers using fixed OCR."""
from collections import Counter
import json
from pathlib import Path

from doclab.metrics import FIELDS
from doclab.pipeline import extract_fields


def main():
    root = Path(__file__).resolve().parent
    truth = {d["id"]: d["fields"] for d in json.loads((root/"data/manifest.json").read_text())}
    raw = json.loads((root/"experiments/predictions.json").read_text())
    scores = []
    for model in ("baseline","improved"):
        for parser in ("baseline","improved"):
            correct = Counter()
            for doc in raw:
                fields, _, _ = extract_fields(doc["runs"][model]["regions"], parser)
                for key in FIELDS:
                    correct[key] += fields[key] == truth[doc["id"]][key]
            scores.append({"layout_model":model,"parser":parser,"field_correct":dict(correct),
                           "documents":len(raw),"field_em":sum(correct.values())/(len(raw)*len(FIELDS))})
    (root/"experiments/ablation.json").write_text(json.dumps(scores,indent=2)+"\n")
    print(scores)


if __name__ == "__main__":
    main()
