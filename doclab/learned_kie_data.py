"""Build train/validation evidence; only synthetic corpus images are used."""
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import json
from pathlib import Path
import random

from PIL import Image

from .model import LayoutPredictor, ROOT
from .pipeline import ocr_regions


def iou(a, b):
    intersection = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
    area = (a[2]-a[0]) * (a[3]-a[1]) + (b[2]-b[0]) * (b[3]-b[1])
    return intersection / max(1, area-intersection)


def ocr_page(doc, layout):
    with Image.open(ROOT / doc["image"]) as image:
        rows = ocr_regions(image)
        roles = layout.predict(image, [r["box"] for r in rows])
    return {**doc, "regions": [dict(r,role=role) for r, role in zip(rows, roles)]}


def prepare(docs, path):
    if any(d["split"] not in {"train", "val"} for d in docs):
        raise ValueError("Training cache accepts only synthetic train/validation documents")
    if path.exists():
        cached = json.loads(path.read_text())
        if [d["id"] for d in cached] != [d["id"] for d in docs]:
            raise ValueError("Training cache IDs disagree with the current manifest")
        return cached
    layout = LayoutPredictor("onnx")
    with ThreadPoolExecutor(max_workers=2) as pool:
        cached = list(pool.map(partial(ocr_page, layout=layout), docs))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cached, ensure_ascii=False))
    return cached


def augment(doc, view):
    """Text/box perturbations for training. Names/amounts/dates stay tied to the source."""
    rng = random.Random(f"kie-37/{doc['id']}/{view}")
    fields = doc["fields"]
    aliases = {"issuer": ("공급자", "상호명", "발급처", "상호", "매장명", "", "사업장명", "발행처"),
               "date": ("거래일자", "작성일", "결제일시", "일자", "", "발행일"),
               "amount": ("청구금액", "결제금액", "총액", "받을 금액", "합계금액", "최종금액", "합계")}
    regions = []
    for original in doc["regions"]:
        row = dict(original)
        field = row.get("field")
        if field:
            prefix = rng.choice(aliases[field])
            sep = rng.choice((" ", " : ", " | ", "　", "")) if prefix else ""
            if prefix and rng.random() < .18:
                prefix = prefix[:-1] + rng.choice("치져켸읻")
            value = fields[field]
            if field == "date":
                value = value.replace("-", rng.choice(("/", "-", ".")))
                if rng.random() < .35:
                    value += " 13:45"
            elif field == "amount":
                value = rng.choice((value, f"{int(value):,}")) + rng.choice(("원", " 원", ""))
            row["text"] = prefix + sep + value
        row["confidence"] = rng.uniform(.55, 1)
        if rng.random() < .20:
            row["role"] = rng.choice(("title", "field", "total", "item"))
        regions.append(row)
    distractors = ("부가세 1,200원", "할인 500원", "소계 7,300원", "현금영수증",
                   "문의 02-1234-5678", "김현수", "제품번호 6400112", "교환기한 2028.12.31")
    for text in rng.sample(distractors, k=2):
        regions.append(dict(text=text, box=rng.choice(regions)["box"][:],
                            confidence=rng.uniform(.7,1),role=rng.choice(("field","item","total"))))
    # Permute the vertical slots as well as list order to weaken fixed-layout cues.
    if view % 2:
        slots = [r["box"] for r in regions]
        rng.shuffle(slots)
        for r, box in zip(regions, slots):
            r["box"] = box
    rng.shuffle(regions)
    return {**doc, "regions": regions}


if __name__ == "__main__":
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("cache",type=Path)
    args=p.parse_args()
    docs=json.loads((ROOT/"data/manifest.json").read_text())
    cached=prepare([d for d in docs if d["split"] in ("train","val")], args.cache)
    print(f"Prepared {len(cached)} OCR pages.")
