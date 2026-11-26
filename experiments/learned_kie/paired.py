"""Page-paired bootstrap for synthetic KIE differences under identical saved OCR inputs."""
import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent


def main():
    records = json.loads((HERE / "predictions.json").read_text())
    methods = list(records[0]["outputs"])
    rng = np.random.default_rng(37)
    indices = rng.integers(0, len(records), size=(10000, len(records)))
    results = {}
    for method in methods:
        if method == "v1_rules":
            continue
        by_page = []
        for page in records:
            ref, challenger = page["outputs"]["v1_rules"], page["outputs"][method]
            by_page.append([int(challenger[k] == v) - int(ref[k] == v) for k,v in page["true"].items()])
        diff = np.asarray(by_page)
        scores = diff.mean(axis=1)
        low, high = np.percentile(scores[indices].mean(axis=1), [2.5,97.5])
        results[method] = {"gained_fields": int((diff == 1).sum()), "lost_fields": int((diff == -1).sum()),
                           "delta_em": float(scores.mean()), "bootstrap_95_percentile_interval": [low, high]}
    (HERE / "paired.json").write_text(json.dumps({"resampling_unit":"page","pages":len(records),"seed":37,
                                                  "resamples":10000, "vs_v1_rules":results}, indent=2) + "\n")


if __name__ == "__main__":
    main()
