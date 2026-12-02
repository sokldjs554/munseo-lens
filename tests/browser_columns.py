"""Exercise the private two-column study in Chromium and record its visible evidence.

Run from the repository root with `python -m tests.browser_columns --output DIR`.
The serving process uses the same interpreter as this test and performs real OCR.
"""
import argparse
import hashlib
from contextlib import contextmanager
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
EXPERIMENT = ROOT / 'experiments/columns'
SIZES = [(1440, 900), (390, 844), (360, 640)]
METHODS = ('baseline', 'data', 'columns', 'both')
FIELDS = ('issuer', 'date', 'amount')


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


@contextmanager
def private_server():
    with subprocess.Popen([sys.executable, '-u', '-m', 'experiments.columns.preview', '--port', '0'],
                          cwd=ROOT, stdout=subprocess.PIPE, text=True) as server:
        try:
            url = server.stdout.readline().strip()
            assert url.startswith('http://127.0.0.1:'), url
            yield url
        finally:
            server.terminate()


def geometry(page):
    return page.evaluate('''() => {
        const bounds = element => {
            const r = element.getBoundingClientRect();
            return [r.x, r.y, r.width, r.height].map(n => Math.round(n * 100) / 100);
        };
        const offscreen = [...document.querySelectorAll('main button, main select, main a, nav a')]
          .filter(el => el.checkVisibility()).filter(el => {
            const r = el.getBoundingClientRect();
            return r.left < -1 || r.right > innerWidth + 1;
          }).map(el => el.innerText.trim() || el.id);
        return {width: innerWidth, scroll_width: document.documentElement.scrollWidth,
                image_rect: bounds(document.querySelector('#source-image')), offscreen};
    }''')


def unclipped(page):
    result = geometry(page)
    assert result['scroll_width'] == result['width'] and not result['offscreen'], result
    return result


def source_links(page, selector):
    links = page.locator(selector).evaluate_all('(links) => links.map(a => a.href)')
    for url in links:
        response = page.request.get(url)
        assert response.ok and response.json(), (url, response.status)
    return [url.split('/experiments/')[-1] for url in links]


def ensure_overlay(image, marker, ref, box):
    # Compare against the locked reference in source pixels, including CSS scaling.
    view = image.bounding_box()
    mark = marker.bounding_box()
    assert view and mark
    for expected, (edge, coord, offset, dim, pixels) in zip(box, (
        ('left', mark['x'], view['x'], view['width'], ref['width']),
        ('top', mark['y'], view['y'], view['height'], ref['height']),
        ('right', mark['x']+mark['width'], view['x'], view['width'], ref['width']),
        ('bottom', mark['y']+mark['height'], view['y'], view['height'], ref['height'])
    )):
        assert abs(coord-offset-expected*dim/pixels) < 1.5, (edge, mark, box, view)


def go(page, view):
    page.locator(f'nav a[href="#{view}"]').click()
    expect(page.locator(f'#{view}-view')).to_be_visible()
    unclipped(page)


def check_live(page, method, expected):
    result = page.locator('#live-result')
    expect(result).to_be_empty()
    with page.expect_response(lambda r: r.url.endswith('/api/columns/read') and r.request.method == 'POST', timeout=60000) as posted:
        page.locator('#rerun').click()
    response = posted.value
    assert response.ok and response.request.post_data_json == {'method': method}
    payload = response.json()
    assert payload['method'] == method and payload['server_ms'] > 0
    actual = {k: payload[k] for k in expected}
    assert actual == expected, f'Fresh server output diverged from frozen {method}'
    expect(result).to_contain_text('클릭부터 결과 표시까지')
    for field in FIELDS:
        expect(result).to_contain_text(display(field, actual['fields'][field]))
    return {'method': method, 'status': response.status, 'server_ms': payload['server_ms'],
            'fields': actual['fields'], 'ocr_rows': len(actual['regions']), 'rendered': result.inner_text()}


def run(browser, url, output, standalone=None):
    source = ROOT / 'experiments/unseen_forms'
    ref = next(row for row in read(source / 'manifest.json') if row['id'] == 'new-settlement-01-clean')
    cases = read(EXPERIMENT / 'runs/discovery.json')
    assert len(cases) == 1 and cases[0]['id'] == ref['id']
    saved = cases[0]['outputs']
    records = []
    for width, height in SIZES:
        page = browser.new_page(viewport={'width': width, 'height': height}, is_mobile=width < 600,
                                has_touch=width < 600, device_scale_factor=1, locale='ko-KR')
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(url)
        expect(page.locator('#headline')).to_contain_text('46,315')
        page.evaluate('document.fonts.ready')
        image = page.locator('#source-image')
        image.evaluate('img => img.decode()')
        assert image.evaluate('img => [img.naturalWidth, img.naturalHeight]') == [ref['width'], ref['height']]
        first = unclipped(page)
        assert first['image_rect'][1] < height and page.evaluate('scrollY') == 0
        gold = {row['field']: row['box'] for row in ref['regions'] if row['field']}
        amount_row = next(r for r in saved['baseline']['regions'] if '46,315' in r['text'])
        ensure_overlay(image, page.locator('#markers .initial'), ref, amount_row['box'])
        overlay_rect = page.locator('#markers .initial').bounding_box()
        assert overlay_rect['y'] + overlay_rect['height'] <= height, overlay_rect
        first['marked_ocr_box'] = overlay_rect
        page.screenshot(path=output / f'discovery-{width}.png', animations='disabled')
        records.append(interact(page, output, width, first, ref, gold, saved))
        assert not errors, errors
        page.close()
    (output / 'browser.json').write_text(json.dumps({'browser': f'Chromium {browser.version}',
        'origin': 'loopback private CPU server', 'checks': records, 'offline': check_offline(browser, standalone)}, ensure_ascii=False, indent=2) + '\n')


def display(field, value):
    if value is None:
        return '빈값'
    return f'{int(value):,}원' if field == 'amount' else value


def interact(page, output, width, first, ref, gold, saved):
    expect(page.locator('.verdict')).to_contain_text('세 필드 모두 빈칸')
    expect(page.locator('#diagnosis-panel .field-row small')).to_have_text(['빈값'] * 3)
    page.locator('#enlarge').click()
    dialog = page.locator('#zoom-dialog')
    expect(dialog).to_be_visible()
    assert dialog.locator('img').evaluate('im => im.naturalWidth') == ref['width']
    page.keyboard.press('Escape')
    expect(dialog).to_be_hidden()
    expect(page.locator('#enlarge')).to_be_focused()
    page.locator('#trace').click()
    for field in ('amount', 'issuer', 'date'):
        tab = page.locator(f'[data-field="{field}"]')
        tab.click()
        expect(tab).to_have_attribute('aria-pressed', 'true')
        expect(page.locator('.trace-facts dd').last).to_have_text('빈값')
        facts = page.locator('#diagnosis-panel .trace-facts')
        if field == 'amount':
            expect(facts).to_contain_text('46,315')
            expect(page.locator('.explanation')).to_contain_text('46,665')
        else:
            expect(facts).to_contain_text('영역 미검출')
        ensure_overlay(page.locator('#source-image'), page.locator('#markers .selected'), ref, gold[field])
    # The overlaid box itself is also an input, with both controls staying in sync.
    page.locator('[data-source-field="issuer"]').click()
    expect(page.locator('[data-field="issuer"]')).to_have_attribute('aria-pressed', 'true')
    go(page, 'comparison')
    table_rows = page.locator('#comparison-record table tbody tr')
    for index, method in enumerate(METHODS):
        selected = saved[method]
        expect(table_rows.nth(index).locator('td')).to_have_text([display(f, selected['fields'][f]) for f in FIELDS])
    calls = []
    for method in METHODS:
        selected = saved[method]
        page.locator(f'[data-method="{method}"]').click()
        expect(page.locator('#live-result')).to_be_empty()
        expect(page.locator(f'[data-method="{method}"]')).to_have_attribute('aria-pressed', 'true')
        record = page.locator('#comparison-record')
        markers = record.locator('.mark')
        expect(markers).to_have_count(len(selected['regions']))
        for index, region in enumerate(selected['regions']):
            ensure_overlay(record.locator('img'), markers.nth(index), ref, region['box'])
        expect(record.locator('.mark.selected')).to_have_count(sum(i is not None for i in selected['evidence'].values()))
        observations = record.locator('.trace-facts dd')
        if method in ('columns', 'both'):
            expect(observations.nth(0)).to_contain_text(ref['fields']['issuer'])
            expect(observations.nth(1)).to_contain_text('2027/02/16')
        else:
            expect(observations.nth(0)).to_have_text('영역 미검출')
            expect(observations.nth(1)).to_have_text('영역 미검출')
        expect(observations.nth(2)).to_contain_text('46,315')
        unclipped(page)
        if width == 1440 or method == 'both':
            calls.append(check_live(page, method, selected))
    page.evaluate('scrollTo(0, 0)')
    page.screenshot(path=output / f'comparison-{width}.png', animations='disabled')
    evidence = source_links(page, '#comparison-view .source-line a')
    if width == 1440:
        delayed_switch(page)
    go(page, 'holdout')
    evidence += source_links(page, '#holdout-view .source-line a')
    audit = check_holdout(page, output, width)
    go(page, 'comparison')
    expect(page.locator('#live-result')).to_be_empty()
    return {'width': width, 'height': page.viewport_size['height'], 'first_view': first,
            'method_ocr_rows': {m: len(saved[m]['regions']) for m in METHODS},
            'live_comparisons': calls, 'raw_links': evidence, 'holdout': audit}


def delayed_switch(page):
    # Delay delivery of a real CPU response until a different condition is visible.
    held = []
    page.route('**/api/columns/read', lambda route: held.append(route))
    with page.expect_request('**/api/columns/read'):
        page.locator('#rerun').click()
    expect(page.locator('#rerun')).to_be_disabled()
    page.locator('[data-method="data"]').click()
    expect(page.locator('#live-result')).to_be_empty()
    assert len(held) == 1
    reply = held[0].fetch()
    assert reply.ok and reply.json()['method'] == 'both'
    held[0].fulfill(response=reply)
    expect(page.locator('#rerun')).to_be_enabled()
    expect(page.locator('#live-result')).to_be_empty()
    page.unroute('**/api/columns/read')


def check_holdout(page, output, width):
    summary = read(EXPERIMENT / 'results/summary.json')
    contrast = summary['paired_by_columns']['2']['columns_minus_data']
    expect(page.locator('.finding-number b')).to_contain_text(f'{100*contrast["delta"]:+.1f}')
    for bound in contrast['ci95']:
        expect(page.locator('.finding-body')).to_contain_text(f'{100*bound:+.1f}')
    page.screenshot(path=output / f'holdout-{width}.png', animations='disabled')
    page.locator('details.timing-details summary').click()
    latency = read(EXPERIMENT / 'results/timing.json')['groups']
    for scope in ('overall', 'columns/1', 'columns/2'):
        page.locator(f'[data-scope="{scope}"]').click()
        scroll = page.locator('#scope-table .table-wrap')
        assert scroll.evaluate('''el => {
            el.scrollLeft = el.scrollWidth;
            const visible = el.querySelector('th:last-child').getBoundingClientRect().right <= el.getBoundingClientRect().right + 1;
            el.scrollLeft = 0;
            return visible;
        }'''), 'Last metric could not be reached'
        for idx, method in enumerate(METHODS):
            row = page.locator('#scope-table tbody tr').nth(idx)
            expect(row).to_contain_text(f'{100*summary["groups"][scope][method]["kie_em"]:.1f}%')
            timing_cells = page.locator('#timing-table tbody tr').nth(idx).locator('td').all_inner_texts()
            raw = latency[scope][method]
            assert timing_cells[0] == str(raw['n']) + '회'
            for cell, quantile in zip(timing_cells[1:], ('p50_ms', 'p95_ms')):
                assert abs(float(cell.removesuffix(' ms')) - raw[quantile]) <= 0.05001
    page.locator('#family-filter').select_option('printing')
    page.locator('#quality-filter').select_option('clean')
    page.locator('#method-filter').select_option('both')
    page.locator('#state-filter').select_option('wrong')
    cards = page.locator('#audit-rows details')
    expect(cards).to_have_count(6)
    card = cards.first
    card.locator('summary').click()
    expect(card.locator('.id-line')).to_have_text('cx-printing-01-clean')
    references = read(EXPERIMENT / 'corpus/test.json')
    ref = next(p for p in references if p['id'] == 'cx-printing-01-clean')
    predictions = read(EXPERIMENT / 'runs/test.json')
    selected = next(p for p in predictions if p['id'] == ref['id'])['outputs']['both']
    for idx, field in enumerate(FIELDS):
        evidence = selected['evidence'][field]
        value = selected['fields'][field]
        state = '보류' if value is None else '정답' if value == ref['fields'][field] else '오답'
        line = '선택 없음' if evidence is None else selected['regions'][evidence]['text']
        expect(card.locator('tbody tr').nth(idx).locator('td')).to_have_text([
            display(field, ref['fields'][field]), display(field, value), state, line])
    original = card.locator('a')
    response = page.request.get(original.evaluate('a => a.href'))
    assert response.ok and response.body() == (EXPERIMENT / 'corpus' / ref['image']).read_bytes()
    if width == 1440:
        card.screenshot(path=output / 'heldout-field-evidence.png', animations='disabled')
    # Same filtered pages have no wrong non-null fills under the old ranker/whole-page arm.
    page.locator('#method-filter').select_option('baseline')
    expect(cards).to_have_count(0)
    page.locator('#state-filter').select_option('held')
    expect(cards).to_have_count(6)
    expect(cards.first).not_to_have_attribute('open', '')
    regression = page.locator('details.regression-list')
    regression.locator('summary').click()
    regression_stats = read(EXPERIMENT / 'results/regression/pages.json')
    losses = {}
    for index, method in enumerate(METHODS[1:]):
        loss = sum(p['methods']['baseline']['states'][f] == 'exact' and p['methods'][method]['states'][f] != 'exact'
                   for p in regression_stats for f in FIELDS)
        losses[method] = loss
        expect(regression.locator('li').nth(index)).to_contain_text(f'필드 {loss}개')
    unclipped(page)
    return {'field_evidence_case': ref['id'], 'gold': ref['fields'], 'both': selected['fields'], 'legacy_lost_fields': losses}


def check_offline(browser, standalone):
    with TemporaryDirectory() as directory:
        html = standalone or Path(directory) / 'study.html'
        if not standalone:
            subprocess.run([sys.executable, str(ROOT / 'scripts/pack_columns_preview.py'), str(html)], check=True)
        context = browser.new_context(viewport={'width': 390, 'height': 844}, offline=True)
        page = context.new_page()
        remote = []
        errors = []
        page.on('request', lambda request: remote.append(request.url) if request.url.startswith(('http:', 'https:')) else None)
        page.on('pageerror', lambda error: errors.append(str(error)))
        # The managed browser blocks file://. Supply exactly one HTML response,
        # then require every interactive resource to work in the offline context.
        entry = 'http://127.0.0.1/research-preview.html'
        page.route(entry, lambda route: route.fulfill(body=html.read_bytes(), content_type='text/html; charset=utf-8'), times=1)
        page.goto(entry)
        expect(page.locator('#headline')).to_contain_text('46,315')
        page.locator('#source-image').evaluate('image => image.decode()')
        go(page, 'comparison')
        expect(page.locator('#live-panel')).to_be_hidden()
        page.locator('[data-method="both"]').click()
        expect(page.locator('#comparison-record .readout')).to_contain_text('정답 1/3개')
        go(page, 'holdout')
        page.locator('#family-filter').select_option('printing')
        card = page.locator('.audit-row').first
        card.locator('summary').click()
        image_width = card.locator('a').evaluate("""async a => {
            const img = new Image();
            img.src = a.href;
            await img.decode();
            return img.naturalWidth;
        }""")
        assert image_width == 865
        summary = page.locator('#holdout-view .source-line a').first.evaluate('async a => (await fetch(a.href)).json()')
        assert summary == read(EXPERIMENT / 'results/summary.json')
        with context.expect_page() as popup:
            card.locator('a').click(modifiers=['Control'])
        original_tab = popup.value
        expect(original_tab.locator('img')).to_be_visible()
        assert original_tab.locator('img').evaluate('image => image.naturalWidth') == image_width
        original_tab.close()
        with context.expect_page() as popup:
            page.locator('#holdout-view .source-line a').first.click(modifiers=['Control'])
        summary_tab = popup.value
        assert json.loads(summary_tab.locator('pre').inner_text()) == summary
        summary_tab.close()
        assert not errors and remote == [entry], (errors, remote)
        context.close()
        return {'saved_interactions': ['discovery', 'comparison', 'filtered held-out image', 'raw summary'],
                'delivery': 'One intercepted initial HTML response, managed Chromium offline',
                'subsequent_network_requests': len(remote) - 1, 'html_bytes': html.stat().st_size,
                'sha256': hashlib.sha256(html.read_bytes()).hexdigest()}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--standalone', type=Path, help='Check an existing single-file preview in addition to live HTTP.')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with private_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path='/usr/bin/chromium')
        try:
            run(browser, url, args.output, args.standalone)
        finally:
            browser.close()
    print('Verified discovery, four saved arms, fresh CPU POSTs and held-out evidence at all three viewports.')
