"""Render the deterministic Korean synthetic benchmark and its line-level annotations."""

import argparse
import json
import math
import random
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FONT = Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")
SEED = 137
QUALITIES = ("clean", "skew", "small_print", "blur", "occlusion", "low_res")
FAMILIES = ("receipt", "invoice")


@dataclass(frozen=True)
class Layout:
    width: int
    height: int
    order: str  # T title, S issuer, D date, I item block, A total
    title_anchor: str
    field_anchor: str
    total_anchor: str
    top: int
    gap: int
    margin: int
    rule: bool


# Positions and field order define each layout independently of its name.
LAYOUTS = {
    "receipt": (
        Layout(440, 510, "TSDIA", "center", "left", "right", 32, 47, 25, True),
        Layout(470, 540, "TSIDA", "left", "left", "left", 43, 50, 38, False),
        Layout(420, 510, "TDSIA", "right", "left", "right", 36, 44, 20, True),
        Layout(450, 535, "TDSIA", "center", "left", "left", 49, 46, 30, False),
        Layout(475, 520, "TSDAI", "left", "right", "right", 39, 45, 26, True),
        Layout(440, 550, "TSDIA", "right", "left", "left", 56, 48, 34, True),
        Layout(465, 515, "TSIDA", "center", "right", "right", 32, 46, 34, False),
    ),
    "invoice": (
        Layout(660, 540, "TDSIA", "center", "left", "right", 43, 48, 46, True),
        Layout(640, 520, "TSDAI", "left", "right", "right", 46, 44, 35, True),
        Layout(620, 545, "TSDIA", "right", "left", "left", 40, 50, 46, False),
        Layout(610, 555, "TDSAI", "center", "left", "right", 50, 50, 42, False),
        Layout(645, 535, "TSIDA", "left", "right", "left", 44, 45, 44, True),
        Layout(650, 545, "TSDAI", "center", "left", "left", 31, 49, 50, True),
        Layout(640, 535, "TDSIA", "left", "right", "right", 53, 45, 41, False),
    ),
}
RECEIPT_ITEMS = ("노트", "연필", "파일", "색종이", "책갈피", "지우개", "수첩", "봉투", "복사용지", "클립")
INVOICE_ITEMS = ("문서 인쇄", "자료 편집", "제본 작업", "표지 제작", "포장 작업", "원고 교정", "시안 제작", "도면 출력")
ISSUER_STEMS = ("모래", "구름", "새벽", "초롱", "다솜", "바람", "누리", "달빛", "산들", "마루", "여울")
ISSUER_ENDINGS = ("문방", "상점", "서점", "상회", "공방", "서림", "상사", "기획", "제작소")


@lru_cache(maxsize=64)
def font(path, size, face):
    return ImageFont.truetype(str(path), size=size, index=face)


def generate_values(rng, family):
    issuer = rng.choice(ISSUER_STEMS) + rng.choice(ISSUER_ENDINGS)
    issue_date = date(2023, 1, 1) + timedelta(days=rng.randrange(1096))
    names = RECEIPT_ITEMS if family == "receipt" else INVOICE_ITEMS
    items = []
    total = 0
    for name in rng.sample(names, rng.randint(2, 4)):
        qty = rng.randint(1, 8)
        unit = rng.randint(5, 199) * (100 if family == "receipt" else 500)
        total += qty * unit
        items.append(f"{name}   {qty}개   {qty * unit:,}원")
    return {"issuer": issuer, "date": issue_date.isoformat(), "amount": str(total)}, items


def lines(layout, family, fields, items):
    title = "구매 영수증" if family == "receipt" else "거래 청구서"
    groups = {
        "T": [(title, "title", None, layout.title_anchor, 34)],
        "S": [("발행처 " + fields["issuer"], "field", "issuer", layout.field_anchor, 23)],
        "D": [("발행일 " + fields["date"], "field", "date", layout.field_anchor, 23)],
        "I": [(s, "item", None, "left", 23) for s in items],
        "A": [(f"합계 {int(fields['amount']):,}원", "total", "amount", layout.total_anchor, 27)],
    }
    for key in layout.order:
        yield from groups[key]


def rotate_boxes(regions, size, angle):
    cx, cy = size[0] / 2, size[1] / 2
    theta = math.radians(angle)
    c, s = math.cos(theta), math.sin(theta)
    for region in regions:
        x1, y1, x2, y2 = region["box"]
        corners = [(cx + c * (x - cx) + s * (y - cy), cy - s * (x - cx) + c * (y - cy))
                   for x in (x1, x2) for y in (y1, y2)]
        xs, ys = zip(*corners)
        region["box"] = [max(0, math.floor(min(xs))), max(0, math.floor(min(ys))),
                         min(size[0], math.ceil(max(xs))), min(size[1], math.ceil(max(ys)))]


def degrade(image, regions, quality, rng):
    if quality == "skew":
        angle = rng.choice((-1, 1)) * rng.uniform(3.5, 6)
        rotate_boxes(regions, image.size, angle)
        return image.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=255)
    if quality == "blur":
        return image.filter(ImageFilter.GaussianBlur(rng.uniform(1.4, 2.2)))
    if quality == "low_res":
        scale = rng.uniform(0.30, 0.43)
        small = image.resize(tuple(round(n * scale) for n in image.size), Image.Resampling.BOX)
        return small.resize(image.size, Image.Resampling.BILINEAR)
    if quality == "occlusion":
        # Preserve the original text as ground truth when tape covers a few characters.
        target = rng.choice([r for r in regions if r["field"]])
        x1, y1, x2, y2 = target["box"]
        width = max(10, (x2 - x1) // 5)
        start = rng.randint(x1 + (x2 - x1) // 3, x2 - width)
        ImageDraw.Draw(image).rectangle((start, y1 + 2, start + width, y2 - 1), fill=225)
    return image


def render(split, family, index, layout_index, quality, font_path=DEFAULT_FONT, face=1):
    layout = LAYOUTS[family][layout_index]
    doc_id = f"{split}-{family}-{index:03d}"
    rng = random.Random(f"{SEED}/{doc_id}")
    fields, items = generate_values(rng, family)
    image = Image.new("L", (layout.width, layout.height), 255)
    draw = ImageDraw.Draw(image)
    regions = []
    y = layout.top + rng.randint(-9, 12)
    shift = rng.randint(-8, 10)
    gap = layout.gap + rng.randint(-4, 4)
    scale = rng.uniform(0.56, 0.68) if quality == "small_print" else rng.uniform(.92, 1.08)
    for text, role, field, anchor, size in lines(layout, family, fields, items):
        fnt = font(font_path, round(size * scale), face)
        l, t, r, b = draw.textbbox((0, 0), text, font=fnt)
        width = r - l
        x = {"left": layout.margin + shift,
             "right": layout.width - layout.margin - width + shift,
             "center": (layout.width - width) // 2 + shift}[anchor]
        if role == "item":
            x += 8
        draw.text((x - l, y - t), text, fill=24, font=fnt)
        box = [x - 2, y - 2, x + width + 2, y + b - t + 2]
        region = {"box": box, "text": text, "role": role, "field": field}
        if field:
            region["value"] = fields[field]
        regions.append(region)
        if layout.rule and role in {"title", "total"}:
            rule_y = y + b - t + 6
            draw.line((layout.margin, rule_y, layout.width - layout.margin, rule_y), fill=152)
        y += max(b - t + 13, gap)
    image = degrade(image, regions, quality, rng)
    record = {"id": doc_id, "split": split, "family": family, "template": f"{family}-{layout_index}",
              "quality": quality, "image": f"data/images/{doc_id}.png", "width": image.width,
              "height": image.height, "regions": regions, "fields": fields}
    return image, record


def examples():
    for split, count, templates in (("train", 90, (0, 1, 2)), ("val", 12, (3, 4)), ("test", 24, (5, 6))):
        for family in FAMILIES:
            for i in range(count):
                if split == "train":
                    quality = "clean" if i < 45 else QUALITIES[1 + (i - 45) % 5]
                    layout_index = templates[i % len(templates)]
                else:
                    quality = QUALITIES[i % len(QUALITIES)]
                    layout_index = templates[(i // len(QUALITIES) + i) % len(templates)]
                yield split, family, i, layout_index, quality


def build(root=ROOT, font_path=DEFAULT_FONT, face=1):
    folder = Path(root) / "data"
    (folder / "images").mkdir(parents=True, exist_ok=True)
    manifest = []
    for args in examples():
        image, record = render(*args, font_path=font_path, face=face)
        image.save(Path(root) / record["image"], compress_level=6)
        manifest.append(record)
    (folder / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="Output repository root")
    parser.add_argument("--font", type=Path, default=DEFAULT_FONT)
    parser.add_argument("--face", type=int, default=1, help="Korean face index, 1 in the default TTC")
    args = parser.parse_args()
    print(f"Rendered {len(build(args.root, args.font, args.face))} documents")
