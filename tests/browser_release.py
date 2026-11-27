"""Open links from the public workbench and verify the release identity and evidence they display."""
import argparse
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright


def verify(browser, site, manifest):
    results = []
    for width, height in ((1440, 900), (390, 844)):
        page = browser.new_page(viewport={"width": width, "height": height}, ignore_https_errors=True)
        live = site.rstrip("/") + "/live/"
        page.goto(live)
        footer = page.locator("#release-link")
        expect(footer).to_have_text(f"릴리스 {manifest['tag']} · {manifest['commit'][:12]}")
        expect(footer).to_have_attribute("title", f"{manifest['tag']} · Git {manifest['commit']}")
        for case_id in ("normal-form", "missing-date", "conflicting-amounts"):
            page.locator(f'.review-paths a[href="?case={case_id}"]').click()
            expect(page.locator("#case-select")).to_have_value(case_id)
            expect(page.locator("#result-origin")).to_contain_text("저장된 분석")
        page.get_by_role("link", name="미학습 양식 독립 평가").click()
        expect(page.locator("main")).to_contain_text("109/216")
        figure = page.locator('img[src*="issuer-selection-failure"]')
        assert figure.evaluate("async im => {await im.decode(); return im.naturalWidth > 0}")
        page.go_back()
        with page.expect_response(lambda r: r.url.endswith("/predictions.json")) as response:
            page.get_by_role("link", name="문서별 원시 예측").click()
        predictions = response.value.json()
        assert len(predictions) == 72
        assert all(set(item["outputs"]) == {"baseline", "rules", "current"} for item in predictions)
        page.goto(live)
        page.get_by_role("link", name="실물 영수증 오독").click()
        expect(page.locator("#selection")).to_contain_text("발행일")
        expect(page.locator("#selection")).to_contain_text("정답 불일치")
        link = urlsplit(page.url)
        assert link.netloc == urlsplit(site).netloc
        assert parse_qs(link.query) == {"doc": ["receipt-02"], "model": ["v2"], "field": ["date"]}
        page.goto(site.rstrip("/") + "/docs/open-source-review.html")
        raw = page.locator('a[href$="/experiments/donut_transfer/results.json"]')
        with page.expect_response(lambda r: r.url.endswith("/donut_transfer/results.json")) as response:
            raw.click()
        assert response.value.json()["independent"] == {"exact": 1, "wrong": 0, "missing": 11}
        results.append({"width": width, "height": height, "cases_opened": 3, "prediction_pages": len(predictions),
                        "mistake_figure_decoded": True, "photo_date_error_opened": True, "donut_results_checked": True})
        page.close()
    return {"browser": browser.version, "site": site, "tag": manifest["tag"], "commit": manifest["commit"],
            "viewports": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--chromium", default="/usr/bin/chromium")
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.chromium)
        try:
            print(json.dumps(verify(browser, args.site, json.loads(args.manifest.read_text())), indent=2))
        finally:
            browser.close()
