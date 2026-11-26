"""Drive the public viewer in Chromium using its recorded predictions as expectations."""
import argparse
import json
import mimetypes
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from playwright.sync_api import expect, sync_playwright


def load_artifact(page, folder):
    def respond(route):
        name = urlsplit(route.request.url).path.lstrip("/") or "index.html"
        path = (folder / name).resolve()
        if path.is_dir():
            path /= "index.html"
        if not path.is_relative_to(folder) or not path.is_file():
            return route.fulfill(status=404)
        route.fulfill(body=path.read_bytes(), content_type=mimetypes.guess_type(path)[0] or "application/octet-stream")
    page.route("https://review.test/**", respond)


def read(page, folder, name, required=True):
    if folder:
        path = folder / name
        if not required and not path.is_file():
            return None
        return json.loads(path.read_text())
    response = page.request.get(urljoin(page.url, name))
    if not required and (not response.ok or "json" not in response.headers.get("content-type", "")):
        return None
    assert response.ok, f"Cannot open {name}"
    return response.json()


def field_value(field, value):
    if value is None or value == "":
        return "미검출"
    if field == "amount" and str(value).isdigit():
        return f"{int(value):,}원"
    return str(value)


def open_view(browser, folder, url, mobile=False):
    size = {"width": 390 if mobile else 1440, "height": 844 if mobile else 900}
    page = browser.new_page(viewport=size, is_mobile=mobile, has_touch=mobile)
    if folder:
        load_artifact(page, folder)
    page.goto(url)
    expect(page.locator("#app")).to_be_visible()
    return page


def inventory(page, group, docs, metrics, extra):
    page.locator("#collection-select").select_option(group)
    picker = page.locator("#document-select")
    assert picker.locator("option").count() == len(docs)
    checked = 0
    for doc in docs:
        picker.select_option(doc["id"])
        image = page.locator("#document-image")
        image.evaluate("img => img.decode()")
        assert image.evaluate("img => img.naturalWidth") == doc["width"]
        runs = dict(doc["runs"])
        if extra and doc["id"] in extra["runs"]:
            runs["forms_v2"] = extra["runs"][doc["id"]]
        for model, run in runs.items():
            control = page.locator(f'[data-model="{model}"]')
            if model == "onnx" and not control.count():
                continue
            control.click()
            expect(picker).to_have_value(doc["id"])
            expect(page.locator("button.box")).to_have_count(len(run["regions"]))
            expected_misses = sum(run["fields"][key] != value for key, value in doc["fields"].items())
            expect(page.locator('[data-view="errors"] .count')).to_have_text(str(expected_misses + len(run["warnings"])))
            rendered = page.locator("#inspection-content").evaluate("""body => [...body.querySelectorAll('.field-card')].map(card =>
                [card.dataset.field, [...card.querySelectorAll('[data-column]')].map(col => [col.dataset.column, col.querySelector('.comp-val').textContent])])""")
            variants = ["improved", "forms_v2"] if model == "forms_v2" else ["baseline", "int8" if model == "int8" else "improved"]
            for field, pair in rendered:
                assert [v for v, _ in pair] == variants
                assert [text for _, text in pair] == [field_value(field, runs[v]["fields"][field]) for v in variants]
            vals = page.locator(".metric-read strong").all_text_contents()
            assert vals == [f'{metrics[model][key] * 100:.1f}%' for key in ("cer", "layout_f1", "kie_em")]
            checked += 1
    return checked


def evidence_and_zoom(page, doc):
    page.locator("#document-select").select_option(doc["id"])
    page.locator('[data-model="improved"]').click()
    run = doc["runs"]["improved"]
    field, index = next((field, i) for field, i in run["evidence"].items() if i is not None)
    row = page.locator(f'.field-card[data-field="{field}"]')
    row.focus()
    page.keyboard.press("Enter")
    box = page.locator(f'.box[data-region="{index}"]')
    expect(box).to_have_attribute("aria-pressed", "true")
    expect(page.locator(".coord")).to_have_text("[" + ", ".join(map(str, run["regions"][index]["box"])) + "] px")
    old_width = page.locator("#paper").bounding_box()["width"]
    page.locator("#zoom-in").click()
    expect(page.locator("#zoom-level")).to_have_text("125%")
    assert page.locator("#paper").bounding_box()["width"] > old_width * 1.15
    page.locator("#zoom-fit").click()
    expect(page.locator("#zoom-level")).to_have_text("100%")
    page.locator('[data-view="text"]').click()
    role = run["regions"][index]["role"]
    page.locator("#role-filter").select_option(role)
    expect(page.locator(".region-row")).to_have_count(sum(r["role"] == role for r in run["regions"]))
    page.locator(f'.region-row[data-region="{index}"]').click()
    expect(box).to_have_attribute("aria-pressed", "true")
    box.click()
    expect(page.locator('[data-view="fields"]')).to_have_attribute("aria-pressed", "true")
    page.locator(".toggle").click()
    expect(page.locator("#boxes")).to_be_hidden()
    page.locator(".toggle").click()
    expect(page.locator("#boxes")).to_be_visible()


def photos(page, examples, metrics):
    page.locator("#collection-select").select_option("transfer")
    for doc in examples:
        page.locator("#document-select").select_option(doc["id"])
        page.locator("#document-image").evaluate("img => img.decode()")
        for model in ("v1", "v2"):
            page.locator(f'[data-model="{model}"]').click()
            summary = metrics["independent"][model]
            expected = [
                f"{summary[key]['exact']}/{summary[key]['denominator']}" for key in ("date", "amount")
            ] + [f"{summary['both_exact']['correct']}/{summary['both_exact']['denominator']}"]
            assert page.locator(".metric-read strong").all_text_contents() == expected
            expect(page.locator("#bench-heading")).to_have_text("실물 전이 평가")
            expect(page.locator("#raw-metrics")).to_have_attribute("href", "transfer/metrics.json")
            expect(page.locator('[data-view="text"]')).to_be_hidden()
            expect(page.locator("button.box")).to_have_count(len(doc["fields"]))
            for field, data in doc["fields"].items():
                card = page.locator(f'.field-card[data-field="{field}"]')
                card.click()
                expect(page.locator(".selection-top")).to_contain_text("정답 위치")
                expect(page.locator(".coord")).to_have_text("[" + ", ".join(map(str, data["box"])) + "] px")
                expect(card.locator(f'[data-column="{model}"] .comp-val')).to_have_text(
                    {"exact":"정답 일치", "abstained":"추출 보류", "wrong":"불일치"}[data[model]])
        expect(page.locator("#source-note a").first).to_have_attribute("href", doc["source_url"])


def capture(page, root, filename):
    if root:
        root.mkdir(parents=True, exist_ok=True)
        page.locator("#document-image").evaluate("img => img.decode()")
        page.evaluate("window.scrollTo(0,0)")
        page.screenshot(path=str(root / filename), full_page=True)


def review(browser, url, folder, screenshots, require_transfer):
    page = open_view(browser, folder, url)
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    base = read(page, folder, "results.json")
    sample = read(page, folder, "showcase.json")
    extra = read(page, folder, "forms-v2.json")
    external = read(page, folder, "transfer/examples.json", required=require_transfer)
    metrics = {**base["metrics"], "forms_v2":extra["metrics"]}
    expect(page.locator("#document-select")).to_have_value("studio-statement")
    expect(page.locator('[data-model="forms_v2"]')).to_have_attribute("aria-pressed", "true")
    expect(page.locator(".live-link")).to_have_attribute("href", "live/")
    capture(page, screenshots, "desktop.png")
    checked = inventory(page, "showcase", sample["documents"], metrics, extra)
    checked += inventory(page, "benchmark", base["documents"], metrics, extra)
    evidence_and_zoom(page, base["documents"][0])
    page.locator("#document-select").select_option("test-receipt-005")
    page.locator('[data-model="forms_v2"]').click()
    page.locator('.field-card[data-field="issuer"]').click()
    capture(page, screenshots, "comparison.png")
    if external:
        photos(page, external["examples"], read(page, folder, "transfer/metrics.json"))
        page.locator("#document-select").select_option("receipt-02")
        page.locator('[data-model="v2"]').click()
        page.locator('.field-card[data-field="date"]').click()
        capture(page, screenshots, "transfer.png")
    for width in (360, 390, 768, 1024, 1440):
        page.set_viewport_size({"width":width, "height":900})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"Overflow at {width}px"
    assert not errors, errors
    page.close()

    touch = open_view(browser, folder, url, mobile=True)
    capture(touch, screenshots, "mobile.png")
    touch.locator('[data-case="market-slip"]').tap()
    expect(touch.locator("#document-select")).to_have_value("market-slip")
    touch.locator("#collection-select").select_option("benchmark")
    touch.locator("#document-select").select_option("test-receipt-004")
    touch.locator('[data-model="improved"]').tap()
    touch.locator('[data-view="errors"]').tap()
    expect(touch.locator("#inspection-content")).to_contain_text("18,600원")
    touch.locator('button.field-card[data-field="amount"]').tap()
    expect(touch.locator("#selection")).to_contain_text("총액")
    touch.locator(".jump").tap()
    expect(touch.locator("button.box.selected")).to_be_focused()
    touch.close()
    print(f"Passed {checked} synthetic document/model comparisons, {len(external['examples']) if external else 0} photographic cases, five viewport widths, zoom, filters and mobile touch. Chromium {browser.version}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", nargs="?", default="https://review.test/")
    parser.add_argument("--artifact", type=Path, help="Test a static bundle inside Chromium without a network server")
    parser.add_argument("--chromium", help="Optional executable path")
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--require-transfer", action="store_true")
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.chromium)
        try:
            review(browser, args.url, args.artifact.resolve() if args.artifact else None, args.screenshots, args.require_transfer)
        finally:
            browser.close()
