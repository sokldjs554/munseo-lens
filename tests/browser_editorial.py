"""Check the editorial spread at the reported width and on small touch screens."""
import argparse
from pathlib import Path
import json
from contextlib import nullcontext
from playwright.sync_api import sync_playwright, expect

from browser_live import local_demo

SIZES = [(1440, 900), (875, 660), (390, 844), (360, 640)]


def check(browser, url, output):
    measurements = []
    for width, height in SIZES:
        page = browser.new_page(viewport={"width": width, "height": height}, is_mobile=width < 600,
                                has_touch=width < 600, device_scale_factor=1, ignore_https_errors=True)
        page.goto(url)
        expect(page.locator("#result-origin")).to_contain_text("저장된 분석")
        page.evaluate("document.fonts.ready")
        page.locator("#source-image").evaluate("image => image.decode()")
        record = page.evaluate("""() => {
          const bounds = sel => {
            const {left, right, top, bottom, width, height} = document.querySelector(sel).getBoundingClientRect();
            return {left, right, top, bottom, width, height};
          };
          return {
            width: innerWidth, height: innerHeight, scroll: scrollY,
            overflow: document.documentElement.scrollWidth > innerWidth,
            fonts: [...document.fonts].filter(f => f.status === "loaded").map(f => f.family),
            amount: bounds('#values [data-field=amount] .value'), image: bounds('#figure'),
            mark: bounds('#boxes .selected'), crop: bounds('#crop'),
            fontsize: parseFloat(getComputedStyle(document.querySelector('[data-field=amount] .value')).fontSize)
          };
        }""")
        assert not record["overflow"] and record["scroll"] == 0, record
        assert {"Munseo Editorial", "Munseo Numerals"} <= set(record["fonts"]), record
        assert record["amount"]["right"] <= record["image"]["left"], record
        for key in ("amount", "image", "mark", "crop"):
            box = record[key]
            assert box["width"] > 0 and box["height"] > 0 and 0 <= box["top"] < box["bottom"] <= height, record
        page.screenshot(path=output/f"editorial-{width}.png", animations="disabled")
        # Native example selection remains keyboard operable under the visible title.
        picker = page.locator("#case-select")
        picker.focus()
        picker.press("End")
        picker.press("Enter")
        expect(picker).to_have_value("conflicting-amounts")
        expect(page.locator("#evidence-reason")).to_contain_text("충돌")
        expect(page.locator('#values [data-field=amount] .value')).to_have_text("확인 필요")
        page.locator("#upload-open").click()
        expect(page.locator("#upload-dialog")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.locator("#upload-dialog")).to_be_hidden()
        measurements.append(record)
        page.close()
    (output/"editorial.json").write_text(json.dumps({"browser": browser.version, "url": "loopback HTTP" if url.startswith("http://127.0.0.1:") else url,
        "first_view": measurements}, indent=2, ensure_ascii=False)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url")
    parser.add_argument("--screens", type=Path, required=True)
    args = parser.parse_args()
    args.screens.mkdir(exist_ok=True, parents=True)
    with nullcontext(args.url) if args.url else local_demo() as url:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path="/usr/bin/chromium")
            try:
                check(browser, url, args.screens)
            finally:
                browser.close()
