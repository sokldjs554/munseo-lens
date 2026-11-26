"""Check the hosted or locally served static reviewer against its own prediction artifact."""
import argparse
import json
import mimetypes
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from playwright.sync_api import expect, sync_playwright


def load_artifact(page, folder):
    # Serve the exact static bundle inside Chromium, without a network dependency.
    def respond(route):
        name = urlsplit(route.request.url).path.lstrip("/") or "index.html"
        path = (folder / name).resolve()
        if not path.is_relative_to(folder) or not path.is_file():
            return route.fulfill(status=404)
        route.fulfill(body=path.read_bytes(), content_type=mimetypes.guess_type(path)[0] or "application/octet-stream")
    page.route("https://review.test/**", respond)


def review(page, base, folder=None):
    if folder:
        load_artifact(page, folder)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(base)
    app = page.locator("#app")
    expect(app).to_be_visible()
    if folder:
        data = json.loads((folder / "results.json").read_text())
    else:
        response = page.request.get(urljoin(page.url, "results.json"))
        assert response.ok
        data = response.json()
    docs = data["documents"]
    sample = page.locator("#document-select")
    assert sample.locator("option").count() == len(docs)

    for doc in docs:
        sample.select_option(doc["id"])
        page.locator("#document-image").evaluate("image => image.decode()")
        assert page.locator("#document-image").evaluate("image => image.naturalWidth") == doc["width"]
        for model in ("baseline", "improved", "int8"):
            run = doc["runs"][model]
            page.locator(f'[data-model="{model}"]').click()
            expect(sample).to_have_value(doc["id"])
            expect(page.locator("button.box")).to_have_count(len(run["regions"]))
            for i, key in enumerate(("cer", "layout_f1", "kie_em")):
                expected = f'{data["metrics"][model][key] * 100:.1f}%'
                expect(page.locator(".metric-value strong").nth(i)).to_have_text(expected)
            mismatch = sum(run["fields"][key] != value for key, value in doc["fields"].items())
            expect(page.locator('[data-view="errors"] .count')).to_have_text(str(mismatch + len(run["warnings"])))

    doc = next(d for d in docs if any(index is not None for index in d["runs"]["improved"]["evidence"].values()))
    sample.select_option(doc["id"])
    page.locator('[data-model="improved"]').click()
    run = doc["runs"]["improved"]
    field, idx = next((field, index) for field, index in run["evidence"].items() if index is not None)
    page.locator('[data-view="fields"]').click()
    field_button = page.locator(f'button.field-card[data-field="{field}"]')
    field_button.focus()
    page.keyboard.press("Enter")
    expect(page.locator(f'button.box[data-region="{idx}"]')).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#selection")).to_contain_text(run["regions"][idx]["text"])

    page.locator('[data-view="text"]').click()
    role = run["regions"][idx]["role"]
    page.locator("#role-filter").select_option(role)
    expect(page.locator(".region-row")).to_have_count(sum(r["role"] == role for r in run["regions"]))
    page.locator(f'.region-row[data-region="{idx}"]').click()
    expect(page.locator(f'button.box[data-region="{idx}"]')).to_have_attribute("aria-pressed", "true")
    page.locator(f'button.box[data-region="{idx}"]').click()
    expect(page.locator('[data-view="fields"]')).to_have_attribute("aria-pressed", "true")
    # The visible switch and the native checkbox share a label.
    page.locator("label.toggle").click()
    expect(page.locator("#boxes")).to_be_hidden()
    page.locator("label.toggle").click()
    expect(page.locator("#boxes")).to_be_visible()
    page.locator('[data-view="errors"]').click()

    for width in (360, 390, 768, 1440):
        page.set_viewport_size({"width": width, "height": 900})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"overflow at {width}px"
        expect(page.locator("#document-image")).to_be_visible()
        expect(page.locator(".inspection")).to_be_visible()
    assert not errors, errors
    print(f"Passed {len(docs)} samples, three variants, evidence, filters, keyboard, and four viewport widths.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", nargs="?", default="https://review.test/")
    parser.add_argument("--artifact", type=Path, help="Run offline against a built static directory")
    parser.add_argument("--chromium", help="Optional executable path for an installed Chromium")
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.chromium)
        try:
            folder = args.artifact.resolve() if args.artifact else None
            review(browser.new_page(viewport={"width": 1440, "height": 900}), args.url, folder)
            mobile = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
            if folder:
                load_artifact(mobile, folder)
            mobile.goto(args.url)
            mobile.locator("#document-select").select_option("test-receipt-004")
            mobile.locator('[data-model="improved"]').tap()
            mobile.locator('[data-view="errors"]').tap()
            expect(mobile.locator("#inspection-content")).to_contain_text("18,600원")
            mobile.locator('button.field-card[data-field="amount"]').tap()
            expect(mobile.locator("#selection")).to_contain_text("총액")
            print("Passed mobile touch error-to-source navigation.", browser.version)
        finally:
            browser.close()
