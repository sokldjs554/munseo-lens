"""Neural candidate scoring with evidence-backed, deterministic value normalization."""
import argparse
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
import json
from pathlib import Path
import re
import unicodedata
import zlib

import numpy as np

from .model import ROOT
from .pipeline import iter_pages, run_pipeline

FIELDS = ("issuer", "date", "amount")
CLASSES = (*FIELDS, "other")
HASH_DIM = 512
N_NUMERIC = 19
DIM = HASH_DIM + N_NUMERIC
DATE = re.compile(r"(?<!\d)(\d{4})\s*[-./년]\s*(\d{1,2})\s*[-./월]\s*(\d{1,2})(?:\s*일)?(?!\d)")
MONEY = re.compile(r"(?<![\d,])(?:₩\s*)?(\d{1,3}(?:\s*,\s*\d{3})+|\d+)(?:\s*원)?(?![\d,])")
ISSUER = re.compile(r"[가-힣A-Za-z][가-힣A-Za-z&.()\s]{1,49}")


@dataclass(frozen=True)
class Candidate:
    field: str
    row: int
    start: int
    end: int
    value: str


def candidates(regions):
    """Offsets are measured in the NFKC-normalized line, before whitespace removal."""
    rows = []
    for index, region in enumerate(regions):
        text = unicodedata.normalize("NFKC", region["text"])
        # Enumerate issuer suffixes even when the label has OCR errors or is absent.
        for start in range(min(16, len(text))):
            suffix = text[start:].rstrip()
            if ISSUER.fullmatch(suffix):
                value = re.sub(r"\s+", "", suffix) if re.fullmatch(r"[가-힣\s]+", suffix) else suffix
                if len(value) >= 2:
                    rows.append(Candidate("issuer", index, start, start + len(suffix), value))
        for match in DATE.finditer(text):
            try:
                value = date(*(int(n) for n in match.groups())).isoformat()
            except ValueError:
                continue
            rows.append(Candidate("date", index, *match.span(), value))
        for match in MONEY.finditer(text):
            digits = re.sub(r"\D", "", match[1])
            if len(digits) <= 18:
                rows.append(Candidate("amount", index, *match.span(), str(int(digits))))
    return rows


@lru_cache(maxsize=32768)
def bucket(ngram):
    return zlib.crc32(ngram.encode()) % HASH_DIM


def add_text(vector, namespace, text):
    shaped = re.sub(r"\d+", "#", "".join(text.lower().split()))
    bounded = "^" + shaped[:48] + "$"
    for n in (1, 2, 3):
        for j in range(len(bounded) - n + 1):
            vector[bucket(namespace + bounded[j:j+n])] = 1


def features(regions, width, height, proposals):
    result = np.zeros((len(proposals), DIM), np.float32)
    for i, c in enumerate(proposals):
        row = regions[c.row]
        text = unicodedata.normalize("NFKC", row["text"])
        prefix = text[:c.start]
        suffix = text[c.end:]
        add_text(result[i], "line:", text)
        add_text(result[i], "prefix:", prefix)
        add_text(result[i], "value:", text[c.start:c.end])
        x1, y1, x2, y2 = row["box"]
        parts = (x1/width, y1/height, x2/width, y2/height,
                 row.get("confidence", 1.), min(len(text)/40, 1), c.start/max(1,len(text)),
                 c.end/max(1,len(text)), min(len(c.value)/18,1),
                 float(bool(prefix) and not prefix[-1].isalnum()), float(bool(suffix.strip())),
                 float("원" in text[c.start:c.end] or "₩" in text[c.start:c.end]),
                 *(float(row.get("role") == r) for r in ("field","total","item","title")),
                 *(float(c.field == f) for f in FIELDS))
        result[i, HASH_DIM:] = parts
    return result


def select(proposals, scores, thresholds):
    fields, evidence = dict.fromkeys(FIELDS), dict.fromkeys(FIELDS)
    for field in FIELDS:
        options = [i for i, c in enumerate(proposals) if c.field == field]
        if not options:
            continue
        best = max(options, key=lambda i: scores[i])
        if scores[best] < thresholds[field]:
            continue
        c = proposals[best]
        fields[field] = c.value
        evidence[field] = {"region": c.row, "normalized_line_span": [c.start, c.end],
                           "logit_margin": float(scores[best])}
    return {"fields": fields, "evidence": evidence}


class LearnedKIE:
    def __init__(self, model_dir=None):
        import onnxruntime as ort

        folder = Path(model_dir or ROOT / "models")
        self.config = json.loads((folder / "kie_config.json").read_text())
        options = ort.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(folder / "kie_ranker.onnx"), options,
                                            providers=["CPUExecutionProvider"])

    def extract(self, regions, width, height):
        proposals = candidates(regions)
        if not proposals:
            return select([], [], self.config["thresholds"])
        vectors = features(regions, width, height, proposals)
        logits = self.session.run(["logits"], {"features": vectors})[0]
        scores = [float(row[FIELDS.index(c.field)] - row[-1]) for c, row in zip(proposals, logits)]
        return select(proposals, scores, self.config["thresholds"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    from .model import LayoutPredictor

    ranker, layout = LearnedKIE(), LayoutPredictor("onnx")
    results = []
    for i, image in enumerate(iter_pages(args.input), 1):
        result = run_pipeline(image, variant="onnx", predictor=layout)
        learned = ranker.extract(result["regions"], result["width"], result["height"])
        results.append({"page": i, "regions": result["regions"], "rules": result["fields"],
                        "learned": learned})
    text = json.dumps({"pages": results}, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(text)
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
