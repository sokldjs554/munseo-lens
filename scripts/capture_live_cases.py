"""Render two synthetic forms, then save four unmodified JSON downloads from the v2.1 browser engine."""
import argparse
from functools import partial
import hashlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import threading

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "demo/live/cases"
FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
SPECS = (
    ("discount-photo", "할인이 적용된 영수증", "photo", "amount"),
    ("normal-form", "필드 3개가 있는 영수증", "form", "amount"),
    ("missing-date", "발행일이 없는 청구서", "form", "date"),
    ("conflicting-amounts", "합계가 두 개인 청구서", "form", "amount"),
)


def generate_form(name, output):
    missing = name == "missing-date"
    image = Image.new("RGB", (590, 575), "#fffefa")
    draw = ImageDraw.Draw(image)
    entries = (["발행처 모래서점", "품목", "문서 파일 1개 12,000원", "노트 1개 3,000원", "합계 15,000원"] if missing else
               ["발행처 모래서점", "발행일 2025-03-19", "합계 15,000원", "합계 18,000원", "문서 파일 1개 12,000원", "노트 1개 3,000원"])
    draw.text((46, 37), "거래 청구서", font=ImageFont.truetype(FONT, 38, index=1), fill="#202020")
    draw.line((48,112,535,112), fill="#68645e", width=2)
    body = ImageFont.truetype(FONT, 29, index=1)
    for i, line in enumerate(entries):
        draw.text((46, 135 + i * 56), line, font=body, fill="#202020")
    image.save(output / (name + ".png"), compress_level=6)


class QuietServer(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


V21_FILES = {
    "app.js": "a9e1184099e836a84b89c0f8da0f6a901107389600f9ef0d83bbd532f7f45948",
    "photo.js": "18224d964d2337052cd755da607ff4a6735c59f717e4b32a32c7c335ac23111e",
    "pipeline.js": "28ec1e23816456f4c1df77303560658d1d1ca9cbc68168dd2ab089265dace5bd",
    "assets.json": "9c632ebb2301aa932c96dd13aeea7dea2d6483229df880e6c7a6ca813946ef8f",
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def annotations(name, data):
    rows = data["regions"]

    def annotate(kind, field, label, value, index):
        return {"kind": kind, "field": field, "label": label, "value": value, "regionIndices": [index],
                "sourceText": rows[index]["text"], "ocrPass": rows[index].get("ocr_pass", "form_psm6")}

    def printed(kind, label, amount):
        text = f"{label} {int(amount):,}원"
        found = [i for i, r in enumerate(rows) if r["text"] == text]
        assert len(found) == 1, (name, text, found)
        return annotate(kind, "amount", label, amount, found[0])

    if name == "discount-photo":
        labels = [("subtotal", "소계", "18000"), ("discount", "할인", "3000"), ("final", "최종결제", "15000")]
        notes = [printed(*args) for args in labels]
        assert notes[-1]["regionIndices"] == [data["evidence"]["amount"]]
        assert data["fields"]["amount"] == "15000" and data["photo"]["rotation_ccw"] == 90
        return notes
    if name == "conflicting-amounts":
        assert data["warnings"] == ["ambiguous_amount"] and data["evidence"]["amount"] is None
        assert data["fields"] == {"issuer":"모래서점", "date":"2025-03-19", "amount":None}
        notes = [printed("conflict", "합계", v) for v in ("15000","18000")]
        assert all(rows[n["regionIndices"][0]]["role"] == "total" for n in notes)
        return notes
    if name == "missing-date":
        assert data["warnings"] == ["missing_date"] and data["evidence"]["date"] is None
        assert data["fields"] == {"issuer":"모래서점", "date":None, "amount":"15000"}
        return [{"kind":"missing", "field":"date", "label":"발행일", "value":None, "regionIndices":[]}]
    assert data["fields"] == {"issuer":"모래서점","date":"2024-04-30","amount":"53600"}
    return [annotate("selected", k, label, data["fields"][k], data["evidence"][k])
            for k, label in (("issuer","발행처"),("date","발행일"),("amount","합계"))]


def write_manifest(output, browser_version):
    entries = []
    for name, title, mode, field in SPECS:
        image = name + (".jpg" if mode == "photo" else ".png")
        result = name + ".json"
        data = json.loads((output / result).read_text())
        assert data["source"] == "browser_local_image"
        assert data["variant"] == ("receipt_photo_onnx_fp32" if mode == "photo" else "onnx_fp32")
        with Image.open(output / image) as source:
            assert source.size == (data["width"], data["height"])
        entries.append({"id":name, "title":title, "mode":mode, "initialField":field,
                        "image":"./cases/" + image, "result":"./cases/" + result,
                        "imageSha256":sha(output/image),"resultSha256":sha(output/result),
                        "annotations":annotations(name,data)})
    manifest = {"version":1,"default":"discount-photo","cases":entries,
                "capture":{"engineTag":"v2.1.0","chromium":browser_version,"runtimeSha256":V21_FILES,
                           "coordinates":"original_image_pixels","indexBase":0,
                           "results":"unmodified JSON downloads from browser UI"}}
    (output/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n")


def capture(root, chromium, output):
    for name, expected in V21_FILES.items():
        if sha(root/"live"/name) != expected:
            raise ValueError(f"Engine file differs from the v2.1.0 release: {name}")
    for name, asset in json.loads((root/"live/assets.json").read_text()).items():
        if sha(root/"live/vendor"/name) != asset["sha256"]:
            raise ValueError(f"Asset digest differs: {name}")
    output.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(root / "live/receipt-photo-example.jpg", output/"discount-photo.jpg")
    shutil.copyfile(root / "samples/test-receipt-006.png", output/"normal-form.png")
    for name in ("missing-date","conflicting-amounts"):
        generate_form(name, output)
    handler = partial(QuietServer, directory=root)
    with ThreadingHTTPServer(("127.0.0.1",0),handler) as server, sync_playwright() as pw:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        browser = pw.chromium.launch(executable_path=chromium)
        try:
            for name, _, mode, _ in SPECS:
                page = browser.new_page(accept_downloads=True)
                page.goto(f"http://127.0.0.1:{server.server_port}/live/")
                if mode == "photo":
                    page.locator('input[value="photo"]').check()
                file = output / (name + (".jpg" if mode == "photo" else ".png"))
                page.locator("#file").set_input_files(file)
                expect(page.locator("#badge")).to_have_text("분석 완료", timeout=120000)
                with page.expect_download() as pending:
                    page.locator("#save").click()
                result_path = output / (name + ".json")
                pending.value.save_as(result_path)
                data = json.loads(result_path.read_text())
                print(name, data["fields"], data["warnings"], flush=True)
                print([(i,r["text"],r["role"]) for i,r in enumerate(data["regions"])], flush=True)
                page.close()
            write_manifest(output, browser.version)
        finally:
            browser.close()
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site-root",required=True,type=Path,help="Built v2.1 static root, containing live/ and samples/")
    parser.add_argument("--chromium",default=shutil.which("chromium"))
    parser.add_argument("--output", type=Path, default=CASES)
    args = parser.parse_args()
    capture(args.site_root.resolve(), args.chromium, args.output.resolve())
