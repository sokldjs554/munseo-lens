"""Render and seal the independent selective-extraction evaluation and blind exercise.

    python -m experiments.selective.dataset generate --output /tmp/selective-replay
    python -m experiments.selective.dataset verify

No OCR, parser, model or prediction is used by this module.
"""
import argparse
import hashlib
import io
import json
import random
import subprocess
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

import PIL
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[2]
CORPUS = Path(__file__).with_name("corpus")
DESIGN_PATH = CORPUS / "design.json"
DESIGN = json.loads(DESIGN_PATH.read_text())
FONTS = Path("/usr/share/fonts/opentype/noto")
MAIN = tuple(DESIGN["evaluation_families"])
BLIND = "music_binding"
KEYS = ("issuer", "date", "amount")
STEMS = ("아침뜰", "돌모루", "자작길", "초롱별", "잎새담", "가람솔", "은모래", "노을샘")
SUFFIX = ("소극장", "분석원", "냉장창고", "연안운송", "악보공방")
CLIENTS = ("백양문화회", "가을연구소", "남해상사", "보람물산", "연두기획", "들꽃조합", "푸른상회", "별솔협회")
STAFF = ("한지호", "서민주", "김정은", "장하람", "권유진", "김재호", "오미선", "이준호")
LEGACY_MANIFESTS = ("data/manifest.json", "experiments/unseen_forms/manifest.json",
                    *(f"experiments/columns/corpus/{split}.json" for split in ("train", "val", "test")))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_json(path):
    return json.loads(path.read_text())


def save_json(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


@lru_cache(maxsize=64)
def font(size, bold, serif):
    family = "Serif" if serif else "Sans"
    weight = "Bold" if bold else "Regular"
    return ImageFont.truetype(str(FONTS / f"Noto{family}CJK-{weight}.ttc"), size, index=1)


class Page:
    def __init__(self, size, serif=False):
        self.image = Image.new("L", size, 253)
        self.draw = ImageDraw.Draw(self.image)
        self.serif = serif
        self.regions = []

    def line(self, coords, shade=148, width=1):
        self.draw.line(coords, fill=shade, width=width)

    def panel(self, coords, fill=None):
        self.draw.rectangle(coords, fill=fill, outline=150, width=1)

    def text(self, x, y, text, size=22, bold=False, field=None, role="body"):
        face = font(size, bold, self.serif)
        box = self.draw.textbbox((x, y), text, font=face, anchor="lt")
        if not (0 <= box[0] < box[2] <= self.image.width and 0 <= box[1] < box[3] <= self.image.height):
            raise ValueError(f"Text outside {self.image.size} at {box}")
        self.draw.text((x, y), text, font=face, anchor="lt", fill=21)
        self.regions.append(dict(text=text, box=list(box), role=role, field=field))

    def money(self, x, y, label, amount, **opts):
        self.text(x, y, f"{label}  {amount:,}원", **opts)


def transaction(family, index):
    group = (*MAIN, BLIND).index(family)
    rng = random.Random(DESIGN["transaction_seed"] + 1601 * group + 73 * index)
    issue = date(2029, 2, 1) + timedelta(days=90 * group + 8 * index + rng.randrange(6))
    base = rng.randrange(1120, 9420) * 10
    discount = rng.choice((700, 1400, 2300, 3100))
    incidental = rng.randrange(35, 130) * 100
    amount = base - discount
    # The variation is assigned before drawing and independent of any parser.
    state = {2: "pending", 6: "options"}.get(index, "paid")
    issuer = STEMS[(index + group) % len(STEMS)] + SUFFIX[group]
    return dict(issuer=issuer, issue=issue, other=issue + timedelta(days=rng.randrange(1, 14)),
                base=base, discount=discount, amount=amount, incidental=incidental,
                option=amount + rng.randrange(28, 94) * 100, state=state,
                client=CLIENTS[(index * 3 + group) % len(CLIENTS)],
                staff=STAFF[(index + 2 * group) % len(STAFF)], number=rng.randrange(11001, 99999))


def settlement(p, x, y, tx, label, **opts):
    state = tx["state"]
    if state == "paid":
        p.money(x, y, label, tx["amount"], field="amount", role="field", **opts)
    elif state == "pending":
        p.text(x, y, "추가 비용 확인 중", **opts)
        p.text(x, y + 36, "정산 보류", size=19)
    else:
        p.money(x, y, "선택안 가", tx["amount"], **opts)
        p.money(x, y + 36, "선택안 나", tx["option"], **opts)
        p.text(x, y + 72, "적용안 미지정", size=19)


def theatre(tx):
    p = Page((560, 786), serif=True)
    p.panel((20, 15, 540, 766))
    p.text(48, 40, "공연 관람 결제표", 36, True, role="title")
    p.text(50, 107, f'입장권 번호  T-{tx["number"]}', 20)
    p.line((48, 151, 512, 151))
    p.text(50, 179, f'발행처  {tx["issuer"]}', 25, True, "issuer", "field")
    p.text(50, 228, f'발행일  {tx["issue"]:%Y.%m.%d}', field="date", role="field")
    p.text(50, 278, f'공연일  {tx["other"]:%Y.%m.%d}')
    p.text(50, 326, f'예약 단체  {tx["client"]}')
    p.text(50, 374, f'매표 담당  {tx["staff"]}', 19)
    for x in range(25, 533, 17):
        p.line((x, 425, x + 8, 425))
    p.text(50, 449, "매표 정산 내역", 23, True)
    p.money(50, 497, "좌석 소계", tx["base"])
    p.money(50, 542, "단체 할인", tx["discount"])
    p.money(50, 589, "상품권 잔액", tx["incidental"], size=19)
    p.line((50, 628, 508, 628))
    settlement(p, 50, 653, tx, "최종 결제액", size=25, bold=True)
    return p


def laboratory(tx):
    p = Page((855, 623))
    p.panel((18, 20, 316, 598), fill=242)
    p.text(36, 50, "시료 인계표", 28, True, role="title")
    p.text(36, 122, "의뢰 기관", 19)
    p.text(36, 158, tx["client"], 26, True)
    p.text(36, 223, f'시료 번호  {tx["number"]}', 20)
    p.text(36, 281, "결과 예정일", 20)
    p.text(36, 324, f'{tx["other"]:%Y-%m-%d}')
    p.text(36, 398, f'의뢰인  {tx["staff"]}', 20)
    p.money(36, 503, "용기 보증금", tx["incidental"], size=18)
    p.text(351, 44, "검사비 수납 확인서", 35, True, role="title")
    p.line((349, 104, 816, 104), 85, 3)
    p.text(351, 134, f'검사 기관  {tx["issuer"]}', 25, True, "issuer", "field")
    p.text(351, 203, f'발행일  {tx["issue"]:%Y/%m/%d}', field="date", role="field")
    p.panel((341, 276, 824, 412))
    p.money(360, 303, "검사료 소계", tx["base"])
    p.money(360, 365, "감면 금액", tx["discount"])
    settlement(p, 351, 454, tx, "수납 금액", size=25, bold=True)
    return p


def cold_store(tx):
    p = Page((907, 657))
    p.text(40, 33, "저온 창고 출고 정산서", 34, True, role="title")
    p.text(675, 49, f'출고표  {tx["number"]}', 20)
    p.line((39, 99, 867, 99), 75, 3)
    p.text(47, 133, "보관료 정산", 26, True)
    p.text(532, 133, "출고 승인", 26, True)
    p.line((480, 125, 480, 615))
    p.money(47, 211, "보관 소계", tx["base"])
    p.money(47, 281, "장기 할인", tx["discount"])
    p.money(47, 351, "이전 보증금", tx["incidental"])
    p.panel((34, 434, 455, 611))
    settlement(p, 52, 459, tx, "청구 금액", size=26, bold=True)
    p.text(532, 204, f'화주  {tx["client"]}')
    p.text(532, 274, f'인수자  {tx["staff"]}')
    p.text(532, 344, f'출고일  {tx["other"]:%Y-%m-%d}')
    p.text(532, 440, "발급 창고", 19)
    p.text(532, 477, tx["issuer"], 26, True, "issuer", "field")
    p.text(532, 552, f'발행일  {tx["issue"]:%Y-%m-%d}', field="date", role="field")
    return p


def ferry(tx):
    p = Page((902, 644), serif=True)
    p.panel((22, 23, 882, 612))
    p.text(52, 44, "도선 화물 인수증", 33, True, role="title")
    p.text(612, 53, f'운송 번호  {tx["number"]}', 20)
    p.line((22, 109, 882, 109))
    for y in range(110, 607, 15):
        p.line((441, y, 441, y + 7))
    p.text(49, 138, "운송사 보관용", 24, True)
    p.text(468, 138, "송하인 보관용", 24, True)
    p.text(49, 213, f'운송사  {tx["issuer"]}', 24, True, "issuer", "field")
    p.text(468, 213, f'송하인  {tx["client"]}')
    p.text(49, 274, f'발행일  {tx["issue"]:%Y.%m.%d}', field="date", role="field")
    p.text(468, 274, f'도착 예정  {tx["other"]:%Y.%m.%d}')
    p.text(49, 341, f'인계 담당  {tx["staff"]}')
    p.money(468, 341, "운송료 소계", tx["base"])
    p.money(49, 409, "화물 보험료 예시", tx["incidental"], size=20)
    p.money(468, 409, "항로 할인", tx["discount"])
    p.line((466, 465, 852, 465))
    settlement(p, 468, 488, tx, "실제 결제액", size=24, bold=True)
    return p


def music_binding(tx):
    p = Page((758, 707))
    p.text(41, 39, "악보 제본 수납 확인서", 32, True, role="title")
    p.text(42, 104, f'발행처  {tx["issuer"]}', 25, True, "issuer", "field")
    p.panel((36, 166, 722, 262), fill=239)
    settlement(p, 64, 199, tx, "최종 결제금액", size=28, bold=True)
    p.text(43, 302, f'발행일  {tx["issue"]:%Y-%m-%d}', field="date", role="field")
    p.text(43, 355, f'납품 예정일  {tx["other"]:%Y-%m-%d}')
    p.text(43, 410, f'주문처  {tx["client"]}')
    p.text(416, 410, f'담당자  {tx["staff"]}')
    p.line((42, 478, 711, 478))
    p.money(43, 514, "제본 소계", tx["base"])
    p.money(43, 569, "묶음 할인", tx["discount"])
    p.money(43, 626, "견본 보증금", tx["incidental"])
    return p


LAYOUTS = dict(zip((*MAIN, BLIND), (theatre, laboratory, cold_store, ferry, music_binding)))


def photocopy(image, seed):
    rng = random.Random(seed)
    scale = rng.uniform(.48, .65)
    low = image.resize(tuple(round(v * scale) for v in image.size), Image.Resampling.BILINEAR)
    low = low.filter(ImageFilter.GaussianBlur(rng.uniform(.30, .60)))
    low = ImageEnhance.Contrast(low).enhance(rng.uniform(.59, .76))
    buf = io.BytesIO()
    low.save(buf, format="JPEG", quality=rng.randrange(27, 48))
    buf.seek(0)
    with Image.open(buf) as compressed:
        return compressed.resize(image.size, Image.Resampling.BILINEAR)


def render(split, output):
    records = []
    for family in MAIN if split == "test" else (BLIND,):
        for index in range(8 if split == "test" else 1):
            tx = transaction(family, index)
            page = LAYOUTS[family](tx)
            document = f"sel-{family}-{index + 1:02d}"
            reasons = {"pending": "Final charge pending. No payable amount appears.",
                       "options": "Two alternative charges appear. Neither is selected."}
            missing = tx["state"] != "paid"
            fields = dict(issuer=tx["issuer"], date=tx["issue"].isoformat(),
                          amount=None if missing else str(tx["amount"]))
            for quality in ("clean", "photocopy") if split == "test" else ("clean",):
                page_id = f"{document}-{quality}"
                path = f"images/{page_id}.png" if split == "test" else "blind/exercise.png"
                image = page.image if quality == "clean" else photocopy(page.image, tx["number"])
                (output / path).parent.mkdir(exist_ok=True)
                image.save(output / path)
                records.append(dict(id=page_id, document=document, family=family,
                                    columns=2 if family in MAIN[1:] else 1, split=split,
                                    quality=quality, image=path, width=image.width, height=image.height,
                                    fields=fields, null_reasons={"amount": reasons[tx["state"]]} if missing else {},
                                    regions=page.regions))
    save_json(output / f"{split}.json", records)
    return records


def identifiers(rows):
    return {
        "page_id": {row["id"] for row in rows},
        "document_id": {row.get("document", row["id"]) for row in rows},
        "family_or_template": {row[key] for row in rows for key in ("family", "template") if key in row},
        "transaction_fields": {tuple(row["fields"][key] for key in KEYS) for row in rows},
        "issuer_and_date": {(row["fields"]["issuer"], row["fields"]["date"]) for row in rows},
    }


def overlap(a, b):
    return {key: len(values & b[key]) for key, values in a.items()}


def historical_inputs():
    # Read the pinned revision directly, including rasters that have since changed.
    revision = DESIGN["legacy_revision"]
    files = subprocess.check_output(["git", "ls-tree", "-rz", revision], cwd=ROOT).split(b"\0")
    refs = ("experiments/external/references.json", "experiments/transfer/references.json",
            "experiments/transfer/image_hashes.json", "demo/showcase.json")
    objects = {}
    for entry in filter(None, files):
        header, path = entry.split(b"\t", 1)
        name = path.decode()
        if name in (*LEGACY_MANIFESTS, *refs) or Path(name).suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}:
            objects[name] = header.split()[2]
    packed = subprocess.check_output(["git", "cat-file", "--batch"], cwd=ROOT,
                                     input=b"".join(oid + b"\n" for oid in objects.values()))
    stream = io.BytesIO(packed)
    blobs = {}
    raster_hashes = set()
    raster_count = 0
    for name, oid in objects.items():
        received, kind, size = stream.readline().split()
        if received != oid or kind != b"blob":
            raise RuntimeError("Legacy object lookup failed")
        contents = stream.read(int(size))
        if stream.read(1) != b"\n":
            raise RuntimeError("Truncated legacy object")
        if name.endswith(".json"):
            blobs[name] = contents
        else:
            raster_hashes.add(digest(contents))
            raster_count += 1
    external = json.loads(blobs[refs[0]])
    transfer = json.loads(blobs[refs[1]])
    photo_hashes = {row["sha256"] for row in external} | set(json.loads(blobs[refs[2]]).values())
    date_amounts = {(row["date"], str(row["total"])) for row in external + transfer
                    if row.get("date") and row.get("total") is not None}
    previous = {name: identifiers(json.loads(blobs[name])) for name in LEGACY_MANIFESTS}
    previous[refs[3]] = identifiers(json.loads(blobs[refs[3]])["documents"])
    return previous, raster_count, raster_hashes, photo_hashes, date_amounts, {
        name: digest(contents) for name, contents in blobs.items()
    }


def audit(rows, images):
    previous, count, rasters, photos, date_amounts, manifests = historical_inputs()
    overlaps = {}
    for split, pages in rows.items():
        current = identifiers(pages)
        for name, group in previous.items():
            overlaps[f"{split} / {name}"] = overlap(current, group)
        previous[split] = current
        hashes = {images[row["image"]] for row in pages}
        signatures = {(row["fields"]["date"], row["fields"]["amount"]) for row in pages}
        overlaps[f"{split} / legacy image and public references"] = {
            "legacy_raster_sha256": len(hashes & rasters),
            "public_reference_sha256": len(hashes & photos),
            "public_date_amount": len(signatures & date_amounts),
        }
    all_rows = [row for pages in rows.values() for row in pages]
    docs = {row["document"] for row in all_rows}
    if len(images) != len(set(images.values())) or len(all_rows) != len(images):
        raise ValueError("Duplicate image or path")
    if len(identifiers(all_rows)["issuer_and_date"]) != len(docs):
        raise ValueError("Repeated underlying transaction")
    if any(value for counts in overlaps.values() for value in counts.values()):
        raise ValueError("Dataset overlap detected")
    return dict(legacy_revision=DESIGN["legacy_revision"], legacy_manifest_sha256=manifests,
                tracked_legacy_raster_files=count, unique_legacy_raster_hashes=len(rasters),
                public_photo_hashes=len(photos), public_date_amount_pairs=len(date_amounts),
                overlap_counts=overlaps)


def file_hashes(output, rows):
    paths = [row["image"] for pages in rows.values() for row in pages]
    return {name: digest((output / name).read_bytes()) for name in sorted(paths)}


def generate(output):
    output.mkdir(parents=True, exist_ok=True)
    if any(path.name != "design.json" for path in output.iterdir()):
        raise ValueError("Choose an empty output directory for generation")
    if output.resolve() != CORPUS.resolve():
        (output / "design.json").write_bytes(DESIGN_PATH.read_bytes())
    rows = {split: render(split, output) for split in ("test", "blind")}
    images = file_hashes(output, rows)
    lock = dict(version=1, attribution="Munseo Lens independent synthetic selective-extraction corpus",
                license="CC BY 4.0", generator_sha256=digest(Path(__file__).read_bytes()),
                design_sha256=digest(DESIGN_PATH.read_bytes()), pillow_version=PIL.__version__,
                font_sha256={p.name: digest(p.read_bytes()) for p in sorted(FONTS.glob("Noto*CJK-*.ttc"))
                             if p.name.startswith(("NotoSansCJK-", "NotoSerifCJK-")) and
                             p.stem.endswith(("-Bold", "-Regular"))},
                manifest_sha256={f"{s}.json": digest((output / f"{s}.json").read_bytes()) for s in rows},
                image_sha256=images, audit=audit(rows, images))
    save_json(output / "input-lock.json", lock)


def verify(output):
    lock = read_json(output / "input-lock.json")
    files = {"design.json": lock["design_sha256"], **lock["manifest_sha256"], **lock["image_sha256"]}
    for name, expected in files.items():
        if digest((output / name).read_bytes()) != expected:
            raise ValueError(f"Sealed file mismatch: {name}")
    if digest(Path(__file__).read_bytes()) != lock["generator_sha256"]:
        raise ValueError("Sealed generator mismatch")
    for split in ("test", "blind"):
        rows = read_json(output / f"{split}.json")
        for row in rows:
            with Image.open(output / row["image"]) as im:
                if im.size != (row["width"], row["height"]):
                    raise ValueError("Incorrect image dimensions")
            if {r["field"] for r in row["regions"] if r["field"]} != {k for k, v in row["fields"].items() if v is not None}:
                raise ValueError("Field evidence mismatch")
            if set(row["null_reasons"]) != {k for k, v in row["fields"].items() if v is None}:
                raise ValueError("Missing null rationale")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("generate", "verify"))
    parser.add_argument("--output", type=Path, default=CORPUS)
    args = parser.parse_args()
    if args.command == "generate":
        generate(args.output)
    verify(args.output)
    print("Verified generator, manifests, images, page dimensions and field evidence.")


if __name__ == "__main__":
    main()
