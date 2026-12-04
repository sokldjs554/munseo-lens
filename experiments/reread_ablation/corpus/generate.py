"""Render the sealed terminal-document holdout with Pillow. Run from any directory."""
import hashlib
import io
import json
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

import PIL
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
FONT_ROOT = Path("/usr/share/fonts/opentype/noto")
PRIOR = [
    "data/manifest.json",
    "experiments/unseen_forms/manifest.json",
    "experiments/columns/corpus/train.json",
    "experiments/columns/corpus/val.json",
    "experiments/columns/corpus/test.json",
    "experiments/selective/corpus/test.json",
    "experiments/selective/corpus/blind.json",
]
FIELDS = ("issuer", "date", "amount")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(name, obj):
    (HERE / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf8")


@lru_cache(None)
def font(size, bold, serif):
    return ImageFont.truetype(str(font_file(bold, serif)), size, index=1)


def font_file(bold, serif):
    family = "Serif" if serif else "Sans"
    weight = "Bold" if bold else "Regular"
    return FONT_ROOT / f"Noto{family}CJK-{weight}.ttc"


class Page:
    def __init__(self, size, serif=False):
        self.image = Image.new("L", size, 252)
        self.draw = ImageDraw.Draw(self.image)
        self.serif = serif
        self.regions = []
        self.gold = dict.fromkeys(FIELDS)

    def text(self, x, y, s, size=21, bold=False, field=None, value=None, role="body"):
        face = font(size, bold, self.serif)
        box = self.draw.textbbox((x, y), s, font=face, anchor="lt")
        assert 0 <= box[0] < box[2] <= self.image.width and 0 <= box[1] < box[3] <= self.image.height, (s, box)
        self.draw.text((x, y), s, font=face, anchor="lt", fill=26)
        line = dict(text=s, box=list(box), role=role, field=field)
        if field:
            assert value and self.gold[field] is None
            line.update(role="field", value=value)
            self.gold[field] = value
        self.regions.append(line)

    def rect(self, *xy, fill=None, width=1):
        self.draw.rectangle(xy, fill=fill, outline=105, width=width)

    def rule(self, *xy, width=1):
        self.draw.line(xy, fill=102, width=width)


NAMES = [
    ["물비늘동물의원", "토리별동물진료소", "잔별숲동물병원"],
    ["나래샘수도사업소", "여울담급수센터", "솔바람수도관리소"],
    ["해솔말통역사무소", "달무리언어센터", "소리담통역조합"],
    ["노을결추모공원", "물안개기억정원", "솔마루안식공원"],
]
MISSING = [
    (None, "amount", None, "issuer", "date", None),
    ("date", None, None, "amount", None, "issuer"),
    (None, "issuer", "amount", None, None, "date"),
    ("amount", None, "date", None, "issuer", None),
]


class Transaction:
    def __init__(self, group, i):
        self.i = i
        self.group = group
        self.day = date(2032, 3, 3) + timedelta(days=group * 67 + i * 11)
        self.money = [26350, 83740, 172600, 116800][group] + [0, 520, 3800, 16700, 2890, 6040][i]
        self.name = NAMES[group][i % 3]
        self.missing = MISSING[group][i]

    def display_date(self, offset=0):
        day = self.day + timedelta(days=offset)
        return [day.strftime("%Y.%m.%d"), day.strftime("%Y/%m/%d"), day.isoformat()][(self.group + self.i) % 3]

    def field(self, page, x, y, key, label, size=23, bold=False):
        raw = {"issuer": self.name, "date": self.day.isoformat(), "amount": str(self.money)}[key]
        printed = {"issuer": self.name, "date": self.display_date(), "amount": f"{self.money:,}원"}[key]
        if key == self.missing:
            printed = {"issuer": "미기입", "date": "미기재", "amount": "산정 보류"}[key]
            page.text(x, y, label + printed, size, bold)
        else:
            page.text(x, y, label + printed, size, bold, key, raw)


def veterinary(t):
    p = Page((720, 580))
    p.text(36, 26, "예방접종 수납 기록", 35, True, role="title")
    p.text(513, 42, f"보호자 보관  V-{318 + t.i}", 17)
    p.rule(30, 86, 690, 86, width=3)
    t.field(p, 36, 105, "issuer", "발행 병원   ")
    t.field(p, 400, 108, "date", "발행일   ", 21)
    p.rect(33, 161, 687, 219, fill=235)
    p.text(49, 181, "동물명   " + ["뭉치", "나리", "보리", "단추", "초롱", "해리"][t.i])
    p.text(334, 183, "등록 구분   반려동물", 19)
    p.text(40, 254, "접종 이력", 23, True)
    p.text(40, 306, "접종일", 18)
    p.text(257, 306, "백신 공급처", 18)
    p.text(506, 306, "약품 기준가", 18)
    p.rule(37, 340, 685, 340)
    p.text(40, 358, t.display_date(-2))
    p.text(257, 358, ["구름빛약품", "마루뜰약재"][t.i % 2])
    p.text(506, 358, f"{12500 + 70 * t.i:,}원")
    p.rect(33, 422, 688, 506, width=2)
    t.field(p, 52, 451, "amount", "이번 수납액     ", 28, True)
    p.text(40, 539, "다음 접종 예정   " + t.display_date(40), 17)
    return p


def meter(t):
    p = Page((516, 762))
    p.rect(20, 20, 496, 742, width=2)
    p.text(39, 44, "급수시설 현장 작업표", 32, True, role="title")
    p.text(41, 99, f"설비 번호   M-{5748 + 7*t.i}")
    p.rule(39, 146, 477, 146)
    p.text(41, 166, "계량기 교체 내역", 24, True)
    for j, (caption, reading) in enumerate([("철거 지침", 519 + t.i*4), ("설치 지침", 2+t.i)]):
        x = 40 + 221*j
        p.rect(x, 217, x+208, 315)
        p.text(x+12, 234, caption, 17)
        p.text(x+12, 269, f"{reading:05d}  ㎥", 26, True)
    p.text(42, 350, "작업일   " + t.display_date(-3), 20)
    p.text(42, 392, "시공 업체   " + ["푸른결배관", "들녘설비"][t.i % 2], 20)
    p.text(42, 434, f"자재 표준가   {39800 + 110*t.i:,}원", 20)
    p.rule(38, 487, 477, 487, width=2)
    t.field(p, 42, 515, "amount", "납부할 금액   ", 26, True)
    t.field(p, 42, 589, "issuer", "발급 기관   ", 22)
    t.field(p, 42, 637, "date", "교부일   ", 21)
    p.text(42, 697, "급수 수용가 보관용", 17)
    return p


def interpreting(t):
    p = Page((842, 530), serif=True)
    p.text(34, 29, "통역 배정 정산서", 36, True, role="title")
    t.field(p, 550, 44, "date", "작성일   ", 20)
    p.rule(32, 93, 811, 93, width=3)
    p.rect(32, 120, 303, 460)
    p.rect(32, 120, 303, 175, fill=232)
    p.text(51, 137, "배정 일정", 24, True)
    p.text(51, 207, t.display_date(-5), 23)
    p.text(51, 259, ["오전 회의", "오후 상담"][t.i % 2], 20)
    p.text(51, 303, ["한 · 영", "한 · 일", "한 · 중"][t.i % 3], 22)
    p.text(51, 386, f"배정 번호  I-{10927+t.i}", 17)
    p.text(329, 134, "정산 명세", 24, True)
    p.text(329, 193, "의뢰 기관   " + ["아람결전시관", "새잎회의원"][t.i % 2])
    p.text(329, 246, f"시간당 기준료   {43000 + 370*t.i:,}원")
    p.text(329, 299, f"선입금   {20000 + 1000*t.i:,}원")
    p.rule(329, 346, 808, 346)
    t.field(p, 329, 379, "amount", "최종 청구액   ", 27, True)
    t.field(p, 35, 486, "issuer", "발행처   ", 23)
    return p


def garden(t):
    p = Page((744, 643), serif=True)
    t.field(p, 35, 26, "issuer", "관리표 발행   ", 23)
    p.text(36, 77, "묘역 돌봄 작업 확인표", 33, True, role="title")
    p.text(536, 90, f"접수  G-{6382+t.i}", 19)
    p.rule(33, 136, 710, 136, width=2)
    p.text(36, 164, "구획 안내도", 23, True)
    p.text(391, 164, "작업 기록", 23, True)
    for cell in range(6):
        cx, cy = 36 + (cell % 3)*102, 221 + (cell//3)*65
        p.rect(cx, cy, cx+92, cy+52, fill=208 if cell == t.i else None)
        p.text(cx+23, cy+18, f"{cell + 1}구", 18, bold=(cell == t.i))
    p.text(37, 368, "음영 표시 구역이 작업 구획임", 17)
    p.text(391, 225, "수행사   " + ["다복뜰조경", "은여울원예"][t.i % 2], 20)
    p.text(391, 282, "완료일   " + t.display_date(-4), 19)
    p.text(391, 340, ["잔디 깎기", "수목 정리", "화단 보수"][t.i % 3], 20)
    p.rule(35, 427, 708, 427)
    p.text(37, 456, f"연간 관리비 참고액   {321000 + 6700*t.i:,}원", 20)
    t.field(p, 37, 517, "amount", "이번 작업 청구액     ", 28, True)
    t.field(p, 393, 593, "date", "확인표 발행일   ", 19)
    return p


def photocopy(image, n):
    scale = (0.55, 0.64, 0.72)[n % 3]
    reduced = image.resize(tuple(round(x * scale) for x in image.size), Image.Resampling.LANCZOS)
    reduced = ImageEnhance.Contrast(reduced).enhance((0.65, 0.74)[n % 2])
    reduced = reduced.filter(ImageFilter.GaussianBlur((0.48, 0.40, 0.33)[n % 3]))
    encoded = io.BytesIO()
    reduced.save(encoded, format="JPEG", quality=(33, 39, 44)[n % 3])
    encoded.seek(0)
    return Image.open(encoded).resize(image.size, Image.Resampling.BICUBIC)


def signature(gold):
    return tuple(gold.get(k) for k in FIELDS)


def audit(rows):
    assert len({r["id"] for r in rows}) == len(rows) == 48
    hashes = {r["image"]: sha(HERE / r["image"]) for r in rows}
    assert len(set(hashes.values())) == len(rows)
    docs = {r["document"] for r in rows}
    families = {r["family"] for r in rows}
    transactions = {signature(r["gold"]) for r in rows}
    assert len(docs) == len(transactions) == 24 and len(families) == 4
    legacy = {}
    for rel in PRIOR:
        file = ROOT / rel
        old = json.loads(file.read_text())
        legacy[rel] = {"sha256": sha(file), "rows": len(old)}
        assert families.isdisjoint({r.get("family") for r in old})
        assert docs.isdisjoint({r.get("document", r["id"]) for r in old})
        assert transactions.isdisjoint({signature(r["fields"]) for r in old})
        prior_hashes = set()
        for r in old:
            im = file.parent / r["image"]
            if not im.exists():
                im = ROOT / r["image"]
            prior_hashes.add(sha(im))
        assert set(hashes.values()).isdisjoint(prior_hashes)
    for doc in docs:
        a, b = [r for r in rows if r["document"] == doc]
        assert {a["quality"], b["quality"]} == {"clean", "degraded"}
        assert a["gold"] == b["gold"] and a["regions"] == b["regions"]
        assert {r["field"]:r["value"] for r in a["regions"] if r["field"]} == {k:v for k,v in a["gold"].items() if v}
    write_json("seal.json", dict(documents=len(docs), images=len(rows), families=sorted(families),
                                manifest_sha256=sha(HERE/"test.json"), generator_sha256=sha(Path(__file__)),
                                pillow=PIL.__version__, font_sha256={p.name:sha(p) for p in
                                [font_file(b,s) for s in (False,True) for b in (False,True)]},
                                prior_manifests=legacy, image_sha256=hashes))


def main():
    (HERE/"images").mkdir(exist_ok=True)
    rows = []
    renderers = [("vet_vaccination", veterinary), ("water_meter", meter),
                 ("interpreter_assignment", interpreting), ("cemetery_garden", garden)]
    for group, (family, render) in enumerate(renderers):
        for i in range(6):
            doc = f"rr-{family}-{i+1:02}"
            p = render(Transaction(group, i))
            for quality in ("clean", "degraded"):
                key = f"{doc}-{quality}"
                rel = f"images/{key}.png"
                image = p.image if quality == "clean" else photocopy(p.image, group*6+i)
                image.save(HERE / rel)
                rows.append(dict(id=key, document=doc, family=family, quality=quality, split="test",
                                 image=rel, width=image.width, height=image.height, gold=p.gold, regions=p.regions))
    write_json("test.json", rows)
    audit(rows)


if __name__ == "__main__":
    main()
