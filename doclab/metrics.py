"""Paired document metrics; all denominators retain misses and spurious regions."""
from collections import Counter
import unicodedata
import numpy as np
from scipy.optimize import linear_sum_assignment

FIELDS = ("issuer", "date", "amount")
ROLES = ("title", "field", "item", "total")


def transcript(regions):
    # The dataset uses single-column reading order. Keep punctuation and digits.
    ordered = sorted(regions, key=lambda r: (sum(r["box"][1::2]), r["box"][0]))
    text = unicodedata.normalize("NFC", "".join(row["text"] for row in ordered))
    return "".join(text.split())


def edit_distance(a, b):
    row = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        next_row = [i]
        for j, cb in enumerate(b, 1):
            next_row.append(min(next_row[-1] + 1, row[j] + 1, row[j - 1] + (ca != cb)))
        row = next_row
    return row[-1]


def iou(a, b):
    intersection = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
    union = (a[2]-a[0])*(a[3]-a[1]) + (b[2]-b[0])*(b[3]-b[1]) - intersection
    return intersection / union if union > 0 else 0.


def matches(actual, predicted):
    if not actual or not predicted:
        return 0
    overlaps = np.asarray([[iou(a["box"], p["box"]) for p in predicted] for a in actual])
    allowed = overlaps >= .5
    # Maximize count first, total overlap second (duplicated detections are false positives).
    weight = allowed * (min(len(actual), len(predicted)) + 1 + overlaps)
    rows, cols = linear_sum_assignment(weight, maximize=True)
    return int(allowed[rows, cols].sum())


def counts(actual, prediction):
    ref, hyp = transcript(actual["regions"]), transcript(prediction["regions"])
    result = Counter(documents=1, chars=len(ref), edits=edit_distance(ref, hyp))
    for role in ROLES:
        gt = [r for r in actual["regions"] if r["role"] == role]
        pred = [r for r in prediction["regions"] if r["role"] == role]
        found = matches(gt, pred)
        for prefix in ("", role + "_"):
            result[prefix+"tp"] += found
            result[prefix+"fp"] += len(pred) - found
            result[prefix+"fn"] += len(gt) - found
    for key in FIELDS:
        result[key] = int(actual["fields"][key] == prediction["fields"].get(key))
    result["whole_document_exact"] = int(all(result[k] for k in FIELDS))
    return result


def summarize(c):
    n = c["documents"]
    def f1(prefix=""):
        tp, fp, fn = (c[prefix+key] for key in ("tp", "fp", "fn"))
        return 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None
    return {"n": n, "cer": c["edits"] / c["chars"] if c["chars"] else None,
            "layout_f1": f1(), "layout_by_role": {r:f1(r+"_") for r in ROLES},
            "kie_em": sum(c[key] for key in FIELDS) / (n * len(FIELDS)),
            "field_em": {key: c[key] / n for key in FIELDS},
            "all_fields_em": c["whole_document_exact"] / n, "counts": dict(c)}
