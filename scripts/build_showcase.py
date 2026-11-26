"""Typeset four independent review documents; run the locked pipelines on their PNGs."""
import argparse
import hashlib
import json
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
FONT_DIR = Path("/usr/share/fonts/opentype/noto")
SOURCE = "추가 검수 샘플, 평가 48장 제외"
SPECS = (
    dict(id="studio-statement", title="온결제작소 납품 청구서", family="invoice",
         quality="clean", issuer="온결제작소", date="2025-08-19", amount=349800,
         items=[("아카이브 파일", 18, 8500), ("라벨 스티커 묶음", 24, 3400), ("도면 보관함", 6, 19200)],
         note="두께가 다른 가로선, 금액 열과 품목 열, 부가 정보를 갖춘 납품 양식."),
    dict(id="market-slip", title="해솔식료품 감열 영수증", family="receipt",
         quality="clean", issuer="해솔식료품", date="2025-09-12", amount=26700,
         items=[("통밀 식빵", 2, 4600), ("무화과 잼", 1, 7900), ("귀리 우유", 3, 3200)],
         note="톱니 모양 절취선과 좁은 인쇄 폭을 가진 식료품점 감열 전표."),
    dict(id="print-invoice", title="여백인쇄소 작업 청구서", family="invoice",
         quality="crease", issuer="여백인쇄소", date="2025-10-08", amount=187000,
         items=[("도록 내지 인쇄", 50, 2200), ("표지 후가공", 50, 1000), ("샘플 제본", 6, 4500)],
         note="접힌 종이의 빛과 그림자가 품목 표의 아래쪽을 가로지르는 작업 청구서."),
    dict(id="cafe-slip", title="모과찻집 기울어진 전표", family="receipt",
         quality="skew_blur", issuer="모과찻집", date="2025-11-03", amount=23800,
         items=[("모과차", 2, 5600), ("밤 양갱", 2, 3800), ("유자차", 1, 5000)],
         note="따뜻한 회색 바닥 위에 놓인 종이를 4.2도 기울이고 초점 흐림을 적용한 전표."),
)


@lru_cache(maxsize=128)
def face(size, style):
    name = {"sans": "NotoSansCJK-Regular", "bold": "NotoSansCJK-Bold",
            "serif": "NotoSerifCJK-Regular", "serif_bold": "NotoSerifCJK-Bold",
            "mono": "NotoSansCJK-Regular"}[style]
    return ImageFont.truetype(str(FONT_DIR / (name + ".ttc")), size, index=6 if style == "mono" else 1)


class Page:
    def __init__(self, size, paper, ink):
        self.image = Image.new("RGB", size, paper)
        self.d = ImageDraw.Draw(self.image)
        self.ink = ink

    def text(self, x, y, text, size, style="sans", *, fill=None, anchor="lt"):
        self.d.text((x, y), text, font=face(size, style), fill=fill or self.ink, anchor=anchor)

    def rule(self, x1, x2, y, fill=None, width=1):
        self.d.line((x1, y, x2, y), fill=fill or self.ink, width=width)

    def dash(self, x1, x2, y):
        for x in range(x1, x2, 13):
            self.rule(x, min(x + 6, x2), y)


def studio(s):
    p = Page((780, 948), "#fbfaf5", "#172d30")
    left, right = 49, 731
    # Abstract folded-sheet maker's mark, constructed from parallel strokes.
    for dx in (0, 9, 18):
        p.d.line((left + dx, 62, left + 20 + dx, 36, left + 40 + dx, 62), fill="#1e4b4d", width=4)
    p.text(119, 40, "ONGYEOL WORKS", 23, "bold")
    p.text(right, 44, "NO. 25–0819", 17, "mono", anchor="rt")
    p.rule(left, right, 88, width=3)
    p.text(left, 125, "납품 청구서", 61, "serif_bold")
    p.text(left + 2, 207, "SUPPLY INVOICE", 17, "mono", fill="#527071")
    p.text(left, 290, "발행처 " + s["issuer"], 29, "bold")
    p.text(left, 345, "발행일 " + s["date"], 25)
    p.text(right, 351, "정산 구분    월별 납품", 20, anchor="rt")
    p.rule(left, right, 405, width=3)
    p.text(left + 6, 428, "품목", 20, "bold")
    for x, label in ((445, "수량"), (573, "단가"), (right - 6, "금액")):
        p.text(x, 428, label, 20, "bold", anchor="rt")
    p.rule(left, right, 470, "#879694")
    for i, (name, qty, price) in enumerate(s["items"]):
        y = 495 + i * 74
        p.text(left + 6, y, name, 25)
        for x, value in ((445, str(qty)), (573, f"{price:,}"), (right - 6, f"{price * qty:,}")):
            p.text(x, y, value, 24, "mono", anchor="rt")
        p.rule(left, right, y + 48, "#b6bfbb")
    p.d.rectangle((left, 734, right, 808), fill="#e6ede8")
    p.text(right - 18, 749, f"합계  {s['amount']:,}원", 37, "bold", anchor="rt")
    p.text(left, 839, "납품 완료 후 발행한 공급 내역입니다.", 19)
    p.rule(left, right, 887, "#778c86")
    p.text(left, 906, "온결제작소  /  납품관리", 16)
    p.text(right, 906, "1 / 1", 15, "mono", anchor="rt")
    return p.image


def thermal(s, cafe=False):
    width, height = (490, 770) if cafe else (470, 780)
    p = Page((width, height), "#fffbed" if cafe else "#fffcf2", "#352e28")
    left, right, center = 34, width - 34, width // 2
    if cafe:
        # Gourd blossom emblem printed in a single ink.
        for px, py in ((-8, -6), (7, -6), (-10, 7), (8, 7)):
            p.d.ellipse((center + px - 5, 40 + py - 5, center + px + 5, 40 + py + 5), outline=p.ink, width=2)
        p.text(center, 77, "모과찻집", 46, "serif_bold", anchor="mt")
        p.text(center, 141, "차와 계절 과자", 19, anchor="mt")
    else:
        p.text(center, 43, "해솔식료품", 49, "bold", anchor="mt")
        p.text(center, 118, "HAESOL  GROCERY", 20, "mono", anchor="mt")
    p.dash(left, right, 177)
    p.text(center, 199, "구 매 영 수 증", 29, "bold", anchor="mt")
    p.text(left, 269, "발행처  " + s["issuer"], 25)
    p.text(left, 314, "발행일  " + s["date"], 25)
    p.dash(left, right, 365)
    p.text(left, 388, "품목", 19, "bold")
    p.text(round(width * .68), 388, "수량", 19, "bold", anchor="rt")
    p.text(right, 388, "금액", 19, "bold", anchor="rt")
    for i, (name, qty, price) in enumerate(s["items"]):
        y = 433 + 50 * i
        p.text(left, y, name, 25)
        p.text(round(width * .68), y, str(qty), 23, "mono", anchor="rt")
        p.text(right, y, f"{qty * price:,}", 23, "mono", anchor="rt")
    p.dash(left, right, 590)
    p.text(left, 615, "합계", 32, "bold")
    p.text(right, 610, f"{s['amount']:,}원", 38, "bold", anchor="rt")
    p.rule(left, right, 670)
    p.text(center, 705, "구매해 주셔서 감사합니다.", 20, anchor="mt")
    # A narrow photographic margin preserves the sawtooth paper edge.
    mask = Image.new("L", p.image.size, 255)
    md = ImageDraw.Draw(mask)
    for x in range(0, width, 14):
        md.polygon(((x, height - 1), (x + 7, height - 8), (x + 14, height - 1)), fill=0)
    margin = 66 if cafe else 27
    canvas = Image.new("RGB", (width + 2 * margin, height + 2 * margin), "#c2bbae" if cafe else "#ddd9ce")
    offset = (margin, margin)
    shade = Image.new("L", canvas.size, 0)
    shade.paste(mask, (margin + 3, margin + 5))
    canvas.paste("#b6aea3", (0, 0, *canvas.size), shade.filter(ImageFilter.GaussianBlur(4)))
    canvas.paste(p.image, offset, mask)
    if cafe:
        canvas = canvas.rotate(4.2, Image.Resampling.BICUBIC, fillcolor="#c2bbae")
        canvas = canvas.filter(ImageFilter.GaussianBlur(1.15))
    return canvas


def print_job(s):
    p = Page((748, 924), "#fbf8f1", "#392d2b")
    left, right, accent = 49, 699, "#86483b"
    p.d.rectangle((left, 44, left + 13, 91), fill=accent)
    p.text(left + 32, 46, "여백인쇄소", 37, "serif_bold", fill=accent)
    p.text(right, 59, "작업번호  YB-1032", 19, "mono", anchor="rt")
    p.rule(left, right, 115, accent, 3)
    p.text(left, 155, "작업 청구서", 57, "serif_bold")
    p.text(left, 248, "의뢰 내용    소책자 인쇄 및 납품", 23)
    p.text(left, 308, "발행처 " + s["issuer"], 25)
    p.text(right, 308, "발행일 " + s["date"], 23, anchor="rt")
    p.rule(left, right, 376, accent, 2)
    p.d.rectangle((left, 378, right, 429), fill="#efe7db")
    xs = [left, 332, 431, 552, right]
    for x in xs:
        p.d.line((x, 378, x, 632), fill="#ab9989", width=1)
    for x, name in zip(xs, ("작업 내역", "수량", "단가", "공급가")):
        p.text(x + 12, 393, name, 19, "bold")
    for i, (name, qty, price) in enumerate(s["items"]):
        y = 430 + 67 * i
        p.rule(left, right, y, "#ab9989")
        p.text(left + 12, y + 20, name, 24)
        for x, value in zip(xs[2:], (str(qty), f"{price:,}", f"{qty * price:,}")):
            p.text(x - 13, y + 21, value, 22, "mono", anchor="rt")
    p.rule(left, right, 631, accent, 2)
    p.text(right, 675, f"합계   {s['amount']:,}원", 38, "bold", anchor="rt")
    p.text(left, 770, "정산 메모", 20, "bold", fill=accent)
    p.text(left, 813, "검수 완료분에 대해 위와 같이 청구합니다.", 22)
    p.rule(left, right, 875, accent)
    p.text(right, 889, "여백인쇄소  ·  제작부", 16, anchor="rt")
    # A broad crease has a pale ridge, a darker flank and a slight diagonal.
    arr = np.asarray(p.image, dtype=np.float32)
    y, x = np.ogrid[:p.image.height, :p.image.width]
    distance = y - (565 + 0.065 * x)
    light = 0.99 - 0.18 * np.exp(-((distance + 9) / 11) ** 2) + 0.06 * np.exp(-(distance / 5) ** 2)
    return Image.fromarray(np.clip(arr * light[:, :, None], 0, 255).astype("uint8"))


def make_images(folder):
    folder.mkdir(parents=True, exist_ok=True)
    renderers = (studio, thermal, print_job, lambda s: thermal(s, cafe=True))
    documents = []
    for spec, renderer in zip(SPECS, renderers, strict=True):
        assert sum(qty * price for _, qty, price in spec["items"]) == spec["amount"]
        image = renderer(spec)
        path = folder / (spec["id"] + ".png")
        image.save(path)
        documents.append({
            **{key: spec[key] for key in ("id", "title", "family", "quality", "note")},
            "source": SOURCE, "template": spec["id"], "image": "showcase/" + path.name,
            "width": image.width, "height": image.height,
            "fields": {"issuer": spec["issuer"], "date": spec["date"], "amount": str(spec["amount"])},
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        })
    return documents


def infer(documents, demo):
    import torch
    from doclab.model import LayoutPredictor
    from doclab.pipeline import ocr_regions, run_pipeline

    torch.set_num_threads(1)
    predictors = {v: LayoutPredictor(v) for v in ("baseline", "improved", "int8")}
    for doc in documents:
        with Image.open(demo / doc["image"]) as image:
            lines = ocr_regions(image)
            doc["runs"] = {v: run_pipeline(image, v, predictor=p, regions=lines) for v, p in predictors.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images-only", action="store_true", help="Render the four PNGs without running models")
    args = parser.parse_args()
    demo = ROOT / "demo"
    docs = make_images(demo / "showcase")
    if not args.images_only:
        infer(docs, demo)
        (demo / "showcase.json").write_text(json.dumps({"documents": docs}, indent=2, ensure_ascii=False) + "\n")
    print("Rendered", len(docs), "review documents")


if __name__ == "__main__":
    main()
