"""Render and checksum a template-disjoint Korean transaction corpus.

Run from the project root with python -m experiments.columns.data. The external
audit reads the original manifests and images without modifying either source.
"""
from collections import Counter
from datetime import date, timedelta
from functools import lru_cache
import hashlib
from itertools import combinations
import json
from pathlib import Path
import random

from PIL import Image, ImageDraw, ImageFont, __version__ as pillow_version


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CORPUS = HERE / "corpus"
FONT_DIR = Path("/usr/share/fonts/opentype/noto")
STYLES = {"sans": "NotoSansCJK", "serif": "NotoSerifCJK"}
QUALITIES = ("clean", "low_res")
# Each family has a separately authored text flow. No base template is shared.
FAMILIES = {
    "train": ("counter", "workshop", "cooperative", "delivery"),
    "val": ("repair", "studio"),
    "test": ("laundry", "rental", "printing"),
}
COLUMNS = {"counter": 1, "workshop": 2, "cooperative": 2, "delivery": 2,
           "repair": 1, "studio": 2, "laundry": 1, "rental": 2, "printing": 2}
REPEATS = {"train": 12, "val": 6, "test": 6}
DESCRIPTION = {
    "counter": "Single counter receipt, running item ledger and centered store line.",
    "workshop": "Facing supplier/customer cards above a shared list of repair charges.",
    "cooperative": "Side-by-side member and settlement registers with a payable figure in the right panel.",
    "delivery": "Dispatch note with a separate issue summary in the margin and consignor entries in the body.",
    "repair": "Single vertical job slip with a running chronology and a detachable payment section.",
    "studio": "Paired production and billing panels with separate heading/value rows.",
    "laundry": "Single-column collection ticket with a receipt stub, collection date, and final amount.",
    "rental": "Two parallel signatures in a bilateral rental agreement, followed by day charges.",
    "printing": "Printer's order worksheet with specifications down the left and a billing ledger down the right.",
}
STEMS = ("초록", "자작", "잔솔", "이음", "마루", "사월", "노을", "구름", "소담", "다온", "윤슬", "모래")
SUFFIX = {"counter": "문구", "workshop": "기계", "cooperative": "농원", "delivery": "택배",
          "repair": "전기", "studio": "사진관", "laundry": "세탁소", "rental": "대여점", "printing": "인쇄소"}
ITEMS = {
    "counter": ("도화지", "색연필"), "workshop": ("부속 교환", "정비 공임"),
    "cooperative": ("사과 한 상자", "배 한 상자"), "delivery": ("기본 운임", "추가 운임"),
    "repair": ("전선 교체", "출장 공임"), "studio": ("증명사진", "추가 인화"),
    "laundry": ("코트 세탁", "셔츠 세탁"), "rental": ("조명 대여", "스탠드 대여"),
    "printing": ("표지 인쇄", "본문 인쇄"),
}


def load_split(split):
    if split not in FAMILIES:
        raise ValueError(f"Unknown split {split!r}")
    return json.loads((CORPUS / f"{split}.json").read_text())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dump(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def font_path(style, bold):
    weight = "Bold" if bold else "Regular"
    return FONT_DIR / f"{STYLES[style]}-{weight}.ttc"


@lru_cache(maxsize=96)
def font(style, size, bold):
    return ImageFont.truetype(str(font_path(style, bold)), size, index=1)  # Korean face


class Sheet:
    def __init__(self, size, rng, style, ink):
        self.image = Image.new("RGB", size, "#fffefa")
        self.draw = ImageDraw.Draw(self.image)
        self.regions = []
        self.style = style
        self.ink = ink
        self.dx = rng.randint(-5, 5)
        self.dy = rng.randint(-4, 4)
        self.font_delta = rng.choice((-1, 0, 0, 1))

    def text(self, x, y, text, role="field", *, field=None, size=25, bold=False):
        x, y = x + self.dx, y + self.dy
        face = font(self.style, size + self.font_delta, bold)
        left, top, right, bottom = self.draw.textbbox((0, 0), text, font=face)
        self.draw.text((x - left, y - top), text, fill=self.ink, font=face)
        box = [x - 1, y - 1, x + right - left + 1, y + bottom - top + 1]
        assert 0 <= box[0] < box[2] <= self.image.width and 0 <= box[1] < box[3] <= self.image.height, (text, box)
        self.regions.append({"text": text, "box": box, "role": role, "field": field})

    def rule(self, x1, y1, x2, y2):
        self.draw.line((x1, y1, x2, y2), fill="#a1aba7", width=2)

    def card(self, x1, y1, x2, y2):
        self.draw.rectangle((x1, y1, x2, y2), outline="#a1aba7", width=2)


def money(amount):
    return f"{amount:,}원"


def transaction(family, index):
    ordinal = [name for names in FAMILIES.values() for name in names].index(family)
    rng = random.Random(378221 + 4096 * ordinal + index)
    issue = date(2028, 1, 5) + timedelta(days=34 * ordinal + index * 2)
    # The 10-won last two digits of a total are not identifiers for the family.
    first = 100 * rng.randint(95, 450)
    second = 100 * rng.randint(16, 125)
    discount = rng.choice((0, 300, 500, 800))
    return rng, {
        "issuer": STEMS[index] + SUFFIX[family], "date": issue.isoformat(),
        "amount": str(first + second - discount)
    }, (first, second), discount, (issue + timedelta(days=3)).isoformat()


def render(family, index):
    rng, fields, costs, discount, due = transaction(family, index)
    sizes = {"counter": (510, 612), "workshop": (840, 548), "cooperative": (870, 543),
             "delivery": (800, 600), "repair": (535, 720), "studio": (850, 590),
             "laundry": (500, 700), "rental": (875, 584), "printing": (865, 585)}
    p = Sheet(sizes[family], rng, rng.choice(("sans", "sans", "serif")), rng.choice(("#181d1c", "#22272c")))
    t = p.text
    date_text = fields["date"].replace("-", rng.choice(("-", ".", "/")))
    issuer = fields["issuer"]
    total = money(int(fields["amount"]))
    buyer = STEMS[(index + 5) % len(STEMS)] + "상사"
    first, second = [f"{desc}   {money(cost)}" for desc, cost in zip(ITEMS[family], costs)]
    less = f"할인   {money(discount)}"
    ref = f"{rng.randint(120000, 970000)}"

    if family == "counter":
        t(42, 32, "문구 구매 영수증", "title", size=35, bold=True)
        t(75, 105, "상호명 " + issuer, field="issuer")
        t(75, 155, "거래일 " + date_text, field="date")
        p.rule(36, 215, 470, 215)
        for j, line in enumerate((first, second, less)):
            t(63, 253 + 59*j, line, "item")
        p.rule(36, 431, 470, 431)
        t(64, 473, "합계 " + total, "total", field="amount", size=31, bold=True)
        t(67, 551, "승인번호 " + ref, size=19)
    elif family == "workshop":
        t(31, 24, "정비 거래명세서", "title", size=35, bold=True)
        p.card(26, 93, 812, 202)
        p.rule(414, 93, 414, 202)
        left, right = (48, 440) if index % 2 == 0 else (440, 48)
        t(left, 119, "공급자 " + issuer, field="issuer")
        t(right, 119, "의뢰처 " + buyer)
        t(left, 165, "전표번호 " + ref, size=20)
        t(right, 165, "발행일 " + date_text, field="date", size=20)
        for j, line in enumerate((first, second, less)):
            t(53, 243 + 55*j, line, "item")
        p.rule(36, 425, 807, 425)
        t(375, 468, "청구금액 " + total, "total", field="amount", size=32, bold=True)
    elif family == "cooperative":
        t(44, 36, "공동 구매 정산표", "title", size=34, bold=True)
        p.rule(35, 99, 836, 99)
        p.rule(422, 113, 422, 497)
        t(57, 144, "판매 농가", size=20)
        t(57, 184, issuer, field="issuer", size=31, bold=True)
        t(57, 272, "주문처 " + buyer)
        t(57, 343, "거래일 " + date_text, field="date")
        for j, line in enumerate((first, second, less)):
            t(448, 146 + 66*j, line, "item")
        t(448, 368, "최종 결제금액", "total")
        t(501, 422, total, "total", field="amount", size=36, bold=True)
    elif family == "delivery":
        t(37, 40, "운송비 영수증", "title", size=36, bold=True)
        p.card(515, 97, 770, 540)
        t(538, 126, "발행일", size=21)
        t(538, 168, date_text, field="date")
        t(538, 247, "운송장 번호", size=20)
        t(538, 295, ref)
        t(44, 135, "운송사 " + issuer, field="issuer", bold=True)
        t(44, 206, "수령처 " + buyer)
        for j, line in enumerate((first, second, less)):
            t(46, 282 + 53*j, line, "item")
        p.rule(34, 447, 485, 447)
        t(42, 484, "결제금액 " + total, "total", field="amount", size=29)
    elif family == "repair":
        t(46, 33, "출장 수리 확인서", "title", size=34, bold=True)
        t(44, 120, "접수번호 " + ref, size=21)
        t(44, 173, "담당 업체", size=21)
        t(68, 212, issuer, field="issuer", size=31)
        t(44, 288, "작업일 " + date_text, field="date")
        p.rule(36, 354, 496, 354)
        for j, line in enumerate((first, second, less)):
            t(51, 387 + 50*j, line, "item")
        p.card(35, 567, 499, 669)
        t(67, 606, "합계 " + total, "total", field="amount", size=32, bold=True)
    elif family == "studio":
        t(43, 37, "사진 제작 내역서", "title", size=35, bold=True)
        p.card(28, 113, 420, 544)
        p.card(427, 113, 823, 544)
        t(53, 148, "제작처", size=20)
        t(53, 190, issuer, field="issuer", size=29)
        t(53, 280, "발행일 " + date_text, field="date")
        t(53, 385, "수령 예정일", size=20)
        t(53, 424, due)
        for j, line in enumerate((first, second, less)):
            t(451, 155 + 65*j, line, "item")
        t(451, 403, "청구 합계", "total")
        t(480, 456, total, "total", field="amount", size=34, bold=True)
    elif family == "laundry":
        t(57, 33, "세탁물 접수증", "title", size=36, bold=True)
        t(48, 103, "접수일 " + date_text, field="date")
        t(48, 152, "찾는 날 " + due)
        p.rule(29, 213, 473, 213)
        for j, line in enumerate((first, second, less)):
            t(55, 246 + 51*j, line, "item")
        t(52, 439, "결제금액 " + total, "total", field="amount", size=30, bold=True)
        for x in range(27, 470, 20):
            p.rule(x, 517, x + 9, 517)
        t(48, 552, "발행처 " + issuer, field="issuer")
        t(48, 622, "보관표 " + ref, size=20)
    elif family == "rental":
        t(37, 35, "장비 대여 계약서", "title", size=36, bold=True)
        t(545, 46, "계약일 " + date_text, field="date", size=23)
        p.rule(30, 105, 843, 105)
        left, right = (51, 464) if index % 2 == 0 else (464, 51)
        t(left, 143, "대여 업체", size=21)
        t(right, 143, "이용 업체", size=21)
        t(left, 186, issuer, field="issuer", size=30)
        t(right, 186, buyer, size=30)
        p.rule(435, 122, 435, 244)
        p.rule(30, 262, 843, 262)
        t(55, 301, first, "item")
        t(455, 301, second, "item")
        t(55, 382, less, "item")
        t(455, 382, "반납일 " + due)
        p.card(41, 464, 834, 548)
        t(243, 488, "대여료 합계 " + total, "total", field="amount", size=31, bold=True)
    elif family == "printing":
        t(42, 33, "인쇄 작업 전표", "title", size=36, bold=True)
        t(478, 47, "의뢰처 " + buyer)
        p.rule(31, 105, 833, 105)
        p.rule(411, 117, 411, 552)
        t(47, 143, "인쇄 사양", size=23, bold=True)
        t(47, 208, "용지   모조지", "item")
        t(47, 266, "제본   무선 제본", "item")
        t(47, 346, "작업번호 " + ref, size=21)
        t(47, 430, "발행일 " + date_text, field="date")
        t(444, 143, "공급자 " + issuer, field="issuer", bold=True)
        for j, line in enumerate((first, second, less)):
            t(444, 209 + 59*j, line, "item")
        t(444, 432, "지급액 " + total, "total", field="amount", size=29, bold=True)
    else:
        raise ValueError(family)
    return p.image, p.regions, fields


def build_split(split):
    records = []
    for family in FAMILIES[split]:
        for index in range(REPEATS[split]):
            clean, regions, fields = render(family, index)
            document = f"cx-{family}-{index + 1:02d}"
            for quality in QUALITIES:
                image = clean
                if quality == "low_res":
                    small = tuple(round(s * .48) for s in clean.size)
                    image = clean.resize(small, Image.Resampling.BOX).resize(clean.size, Image.Resampling.BILINEAR)
                page_id = f"{document}-{quality}"
                filename = f"images/{page_id}.png"
                image.save(CORPUS / filename)
                records.append({"id": page_id, "document": document, "template": family,
                                "family": family, "columns": COLUMNS[family], "split": split,
                                "quality": quality, "image": filename, "width": image.width,
                                "height": image.height, "regions": regions, "fields": fields})
    dump(CORPUS / f"{split}.json", records)
    return records


def identities(records, base):
    return {
        "page": {r["id"] for r in records},
        "transaction": {r.get("document", r["id"]) for r in records},
        "family": {str(r["template"]) for r in records},
        "field_triple": {tuple(r["fields"].get(k) for k in ("issuer", "date", "amount")) for r in records},
        "image_sha256": {digest(base / r["image"]) for r in records},
    }


def create_lock(splits):
    groups = {name: identities(records, CORPUS) for name, records in splits.items()}
    legacy = {"legacy": (ROOT / "data/manifest.json", ROOT),
              "discovery_suite": (ROOT / "experiments/unseen_forms/manifest.json", ROOT / "experiments/unseen_forms")}
    for name, (path, base) in legacy.items():
        groups[name] = identities(json.loads(path.read_text()), base)
    audit = {}
    for a, b in combinations(groups, 2):
        if a not in splits and b not in splits:
            continue
        counts = {key: len(values & groups[b][key]) for key, values in groups[a].items()}
        if any(counts.values()):
            raise RuntimeError(f"Identity overlap {a}/{b}: {counts}")
        audit[f"{a}/{b}"] = counts
    for split, data in splits.items():
        counts = Counter(r["document"] for r in data)
        ids = groups[split]
        if (len(data) != len(ids["page"]) or len(data) != len(ids["image_sha256"])
                or len(counts) != len(ids["field_triple"]) or set(counts.values()) != {len(QUALITIES)}):
            raise RuntimeError(f"Duplicate or incomplete records in {split}")
    return {
        "version": 1, "provenance": "All pages/annotations are original fictional Korean transactions created by Munseo Lens contributors for this experiment.",
        "dataset_license": "CC BY 4.0", "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "generation": {"generator_sha256": digest(Path(__file__)), "pillow": pillow_version,
                       "fonts": {font_path(s, b).name: digest(font_path(s, b)) for s in STYLES for b in (False, True)},
                       "typeface": "Noto Sans CJK KR and Noto Serif CJK KR, SIL Open Font License 1.1",
                       "quality": "Original RGB and 48% BOX downsample with bilinear upsample. Both retain original pixel coordinates."},
        "registry": {name: {"split": split, "columns": COLUMNS[name], "structure": DESCRIPTION[name]}
                     for split, names in FAMILIES.items() for name in names},
        "counts": {s: {"families": len(FAMILIES[s]), "documents": len(groups[s]["transaction"]), "pages": len(rr)}
                   for s, rr in splits.items()},
        "manifest_sha256": {s: digest(CORPUS / f"{s}.json") for s in splits},
        "legacy_manifest_sha256": {s: digest(path) for s, (path, _) in legacy.items()},
        "discovery_only": "new-settlement-01-clean and all related views excluded; overlap audit includes entire unseen_forms manifest.",
        "overlap_counts": audit,
        "image_sha256": {r["image"]: digest(CORPUS / r["image"]) for records in splits.values() for r in records},
    }


def main():
    (CORPUS / "images").mkdir(parents=True, exist_ok=True)
    # Seal the new test before exposing the training and validation manifests.
    splits = {s: build_split(s) for s in ("test", "train", "val")}
    lock = create_lock(splits)
    dump(CORPUS / "input-lock.json", lock)
    print(json.dumps(lock["counts"]))


if __name__ == "__main__":
    main()
