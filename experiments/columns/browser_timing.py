"""Measure the fixed document from review-button click through visible browser output."""
import argparse
import json
from pathlib import Path
import re
from threading import Thread

import numpy as np
from playwright.sync_api import expect, sync_playwright

from experiments.columns.preview import METHODS, ResearchServer


def observations(page, url, repeats):
    page.goto(url + '#comparison')
    samples = []
    for cycle in range(repeats + 1):
        shift = cycle % len(METHODS)
        for method in METHODS[shift:] + METHODS[:shift]:
            page.locator(f'[data-method="{method}"]').click()
            with page.expect_response(lambda r: r.url.endswith('/api/columns/read')) as response:
                page.locator('#rerun').click()
            result = response.value.json()
            assert result['method'] == method
            pane = page.locator('#live-result')
            expect(pane).to_contain_text("클릭부터 결과 표시까지")
            match = re.search(r"클릭부터 결과 표시까지 ([\d,]+) ms", pane.inner_text())
            if not match:
                raise AssertionError("Missing click-to-paint measurement")
            if cycle:
                samples.append({"repeat":cycle, "method":method, "server_ms":result["server_ms"],
                                "click_to_paint_ms":int(match[1].replace(',', ''))})
    return samples


def measure(repeats):
    results = []
    with ResearchServer(('127.0.0.1', 0)) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(executable_path='/usr/bin/chromium')
        try:
            for w,h in ((1440,900),(390,844)):
                p = browser.new_page(viewport={"width":w,"height":h},is_mobile=w<500,has_touch=w<500)
                samples = observations(p, f'http://127.0.0.1:{server.server_port}/demo/columns/', repeats)
                figures = {}
                for method in METHODS:
                    times = [s["click_to_paint_ms"] for s in samples if s["method"] == method]
                    figures[method] = {"n":len(times),"p50_ms":float(np.median(times)),
                                       "p95_ms":round(float(np.percentile(times,95)),1)}
                results.append({"width":w,"height":h,"samples":samples,"click_to_paint":figures})
                p.close()
            return {"case":"new-settlement-01-clean", "chromium":browser.version,
                    "scope":"Private same-host HTTP, fixed PNG already present on server. Includes request, "
                            "PNG open/decode, fresh OCR and KIE, response and two animation frames after "
                            "DOM update. Excludes upload, browser startup and model loading. One full warmup "
                            "per arm and viewport. Mobile viewport emulated on same CPU.",
                    "viewports":results}
        finally:
            browser.close()
            server.shutdown()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--repeats', type=int, default=8)
    args = parser.parse_args()
    if args.repeats < 2:
        parser.error('Choose at least two repeats.')
    args.output.write_text(json.dumps(measure(args.repeats), indent=2)+'\n')
