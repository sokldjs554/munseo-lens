"""Measure source/field visibility and exercise the saved and fresh browser receipt paths."""
import argparse
import contextlib
import hashlib
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from browser_live import ROOT, local_demo

SCREEN_DIR = ROOT / "docs/screens/live-v22"
SIZES = {"desktop": (1440, 900), "mobile": (390, 844)}

# Native hit testing within the viewport-clipped element. A sibling canvas
# showing a magnified crop never counts as the document or its selected line.
GEOMETRY = """({field}) => {
  const image = document.querySelector('#source-image');
  const box = document.querySelector('#boxes .selected');
  const val = document.querySelector('#values [data-field="'+field+'"]');
  const find = el => {
    if (!el || !el.getClientRects().length) return null;
    const r=el.getBoundingClientRect(), edgesX=[r.left,r.right,0,innerWidth], edgesY=[r.top,r.bottom,0,innerHeight];
    for (const node of document.querySelectorAll('body *')) {
      const t=node.getBoundingClientRect();
      if(t.width && t.height && t.right>r.left && t.left<r.right && t.bottom>r.top && t.top<r.bottom){
        edgesX.push(t.left,t.right); edgesY.push(t.top,t.bottom);
      }
    }
    const clip=(arr,l,h)=>[...new Set(arr.filter(v=>v>=l && v<=h))].sort((a,b)=>a-b);
    const xs=clip(edgesX,Math.max(r.left,0),Math.min(r.right,innerWidth));
    const ys=clip(edgesY,Math.max(r.top,0),Math.min(r.bottom,innerHeight));
    let pixels=0;
    for(let i=1;i<xs.length;i++) for(let j=1;j<ys.length;j++) {
      const top=document.elementFromPoint((xs[i-1]+xs[i])/2,(ys[j-1]+ys[j])/2);
      if(top && (el.contains(top) || (el===image && top.closest('#boxes')))) pixels+=(xs[i]-xs[i-1])*(ys[j]-ys[j-1]);
    }
    const round=n=>+n.toFixed(1);
    return {rect:[r.x,r.y,r.width,r.height].map(round), visible_area_px2:Math.round(pixels),
       visible_fraction: +(pixels/(r.width*r.height)||0).toFixed(3)};
  };
  return {viewport:[innerWidth,innerHeight],page_scroll_y:Math.round(scrollY),
      field, source:find(image), selected_box:find(box), value:find(val), crop:find(document.querySelector('#crop')),
      overflow:document.documentElement.scrollWidth>innerWidth};
}"""


def geometry(page, field):
    return page.evaluate(GEOMETRY, {"field": field})


def create_page(browser, kind):
    w, h = SIZES[kind]
    return browser.new_page(viewport={"width": w, "height": h}, is_mobile=kind == "mobile",
                            has_touch=kind == "mobile", device_scale_factor=1, accept_downloads=True, ignore_https_errors=True)


def save_screen(page, folder, name):
    page.screenshot(path=str(folder / (name + ".png")), animations="disabled")


def before(browser, url, folder):
    out = {"browser": browser.version, "release": "v2.1", "cases": {}}
    for kind in SIZES:
        page = create_page(browser, kind)
        page.goto(url)
        page.locator(".drop-art img").evaluate("img => img.decode()")
        expect(page.locator("#preview")).to_be_hidden()
        save_screen(page, folder, "before-" + kind)
        records = {"first_screen": geometry(page, "amount")}
        page.locator("#example").click()
        expect(page.locator("#badge")).to_have_text("분석 완료", timeout=120000)
        page.locator("#values .evidence").last.click()
        expect(page.locator('#values [data-field=amount]')).to_have_text("53,600원")
        records["normal_after_amount_click"] = geometry(page, "amount")
        save_screen(page, folder, "before-normal-" + kind)
        page.locator("input[value=photo]").check()
        page.locator("#example").click()
        expect(page.locator("#badge")).to_have_text("분석 완료", timeout=120000)
        page.locator("#values .evidence").last.click()
        expect(page.locator('#values [data-field=amount]')).to_have_text("15,000원")
        records["discount_after_amount_click"] = geometry(page, "amount")
        save_screen(page, folder, "before-photo-" + kind)
        out["cases"][kind] = records
        page.close()
    return out


# Expected values independently specified before exercising the UI. In particular,
# two plausible totals are evidence for abstention, not two acceptable answers.
EXPECTED = {
    "discount-photo": {"issuer": "가상문방", "date": "2025-03-19", "amount": "15000"},
    "normal-form": {"issuer": "모래서점", "date": "2024-04-30", "amount": "53600"},
    "missing-date": {"issuer": "모래서점", "date": None, "amount": "15000"},
    "conflicting-amounts": {"issuer": "모래서점", "date": "2025-03-19", "amount": None},
}


def select_case(page, case_id):
    page.locator("#case-select").select_option(case_id)
    expect(page.locator("#badge")).to_have_text("저장된 결과", timeout=30000)
    expect(page.locator("#result-origin")).to_contain_text("저장된 분석")
    page.locator("#source-image").evaluate("image => image.decode()")


def download(page):
    with page.expect_download() as pending:
        page.locator("#save").click()
    return json.loads(Path(pending.value.path()).read_text())


def start_progress_trace(page):
    page.evaluate("""() => {
      window.progressTrace = [];
      window.statusObserver?.disconnect();
      const first = performance.now();
      const sample = () => {
        const p=document.querySelector('#progress');
        const badge=document.querySelector('#badge').textContent;
        const label=document.querySelector('#status').textContent;
        const last=window.progressTrace.at(-1);
        if (!last || last.badge!==badge || last.label!==label) {
          window.progressTrace.push({ms:Math.round(performance.now()-first),badge,label,
                                    value:p.hidden?null:p.value});
        }
      };
      window.statusObserver = new MutationObserver(sample);
      window.statusObserver.observe(document.querySelector('.status-line'),{subtree:true,childList:true,attributes:true});
    }""")


def check_pixels(page, result, index):
    """Compare every RGBA byte to a separately drawn crop in original-pixel space."""
    measured = page.evaluate("""({rect,rotation}) => {
      const im=document.querySelector('#source-image'), crop=document.querySelector('#crop');
      const [x1,y1,x2,y2]=rect;
      const pad=Math.max(3,Math.min(12,Math.round(Math.min(x2-x1,y2-y1)*.12)));
      const left=Math.max(0,x1-pad),top=Math.max(0,y1-pad);
      const w=Math.min(im.naturalWidth,x2+pad)-left,h=Math.min(im.naturalHeight,y2+pad)-top;
      const scale=Math.min(2,1200/Math.max(w,h));
      const ref=document.createElement('canvas'), swapped=rotation%180!==0;
      ref.width=Math.max(1,Math.round((swapped?h:w)*scale));
      ref.height=Math.max(1,Math.round((swapped?w:h)*scale));
      const ctx=ref.getContext('2d');ctx.fillStyle='white';ctx.fillRect(0,0,ref.width,ref.height);
      ctx.translate(ref.width/2,ref.height/2);ctx.rotate(-rotation*Math.PI/180);
      ctx.drawImage(im,left,top,w,h,-w*scale/2,-h*scale/2,w*scale,h*scale);
      if(ref.width!==crop.width || ref.height!==crop.height) return {bytes:0,mismatch:'size'};
      const a=ctx.getImageData(0,0,ref.width,ref.height).data;
      const b=crop.getContext('2d').getImageData(0,0,crop.width,crop.height).data;
      return {bytes:a.length,mismatch:a.findIndex((value,i)=>b[i]!==value)};
    }""", {"rect": result["regions"][index]["box"], "rotation": result.get("photo", {}).get("rotation_ccw", 0)})
    assert measured["mismatch"] == -1, measured
    return measured["bytes"]


def check_box(page, result, index):
    """Independently transform original-image corners into the upright source frame."""
    x, y, r, b = result["regions"][index]["box"]
    w, h = result["width"], result["height"]
    turn = result.get("photo", {}).get("rotation_ccw", 0)
    upright = {0:(x,y,r,b,w,h),90:(y,w-r,b,w-x,h,w),180:(w-r,h-b,w-x,h-y,w,h),
               270:(h-b,x,h-y,r,h,w)}[turn]
    x, y, r, b, w, h = upright
    box = page.locator("#boxes .selected")
    expect(box).to_have_attribute("data-line", str(index))
    actual = box.bounding_box()
    source = page.locator("#source-image").bounding_box()
    target = [source["x"]+x*source["width"]/w, source["y"]+y*source["height"]/h,
              (r-x)*source["width"]/w, (b-y)*source["height"]/h]
    assert all(abs(actual[k]-v) <= 1.25 for k, v in zip(("x","y","width","height"),target)), (actual,target)


def check_pair(page, field, result, index):
    check_box(page, result, index)
    byte_count = check_pixels(page, result, index)
    view = geometry(page, field)
    assert not view["overflow"], view
    # Require readable source, selected box, field and independent evidence crop
    # at the same instant, without any scrolling performed by the test.
    for name in ("source","selected_box","value","crop"):
        item = view[name]
        assert item and item["visible_area_px2"] > 0, (name, view)
    assert min(view["selected_box"]["visible_fraction"], view["value"]["visible_fraction"]) > .9, view
    assert view["crop"]["visible_fraction"] > .65, view
    return {"view": view, "crop_rgba_bytes_checked": byte_count, "index": index}


def field_button(page, field):
    return page.locator(f'#values button[data-field="{field}"]')


def review_case(page, case, gold, kind, folder, screenshots):
    rows = {}
    case_id = case["id"]
    for field, expected in EXPECTED[case_id].items():
        row = field_button(page, field)
        row.click()
        index = gold["evidence"][field]
        if index is None:
            expect(row.locator(".value")).to_have_text("확인 필요")
            expect(page.locator("#crop")).to_be_hidden()
            expect(page.locator("#boxes .selected")).to_have_count(0)
            rows[field] = {"abstention": True, "message": page.locator("#evidence-reason").inner_text()}
        else:
            normalized = f"{int(expected):,}" if field == "amount" else expected
            expect(row).to_contain_text(normalized)
            rows[field] = check_pair(page, field, gold, index)
    if case_id == "missing-date":
        field_button(page, "date").click()
        expect(page.locator("#crop")).to_be_hidden()
        assert "missing_date" in gold["warnings"]
        expect(field_button(page,"date")).to_contain_text("미검출")
        if screenshots and kind=="mobile":
            save_screen(page,folder,"after-missing-mobile")
    if case_id in ("discount-photo", "conflicting-amounts"):
        selector = "#amount-explanation .calculation-part[data-line]" if case_id=="discount-photo" else "#evidence-reason .candidate[data-line]"
        field_button(page,"amount").click()
        nodes = page.locator(selector)
        links = {a["regionIndices"][0]: a for a in case["annotations"]}
        assert sorted(int(s) for s in nodes.evaluate_all("nodes=>nodes.map(n=>n.dataset.line)")) == sorted(links)
        rows["amount_source_rows"] = []
        for i, annotation in links.items():
            page.locator(selector+f'[data-line="{i}"]').click()
            expect(page.locator("#evidence-text")).to_contain_text(annotation["sourceText"])
            check = check_pair(page, "amount", gold, i)
            rows["amount_source_rows"].append({"ocr":annotation["sourceText"], **check})
        if case_id == "conflicting-amounts":
            assert gold["fields"]["amount"] is None and "ambiguous_amount" in gold["warnings"]
            expect(field_button(page,"amount").locator(".value")).to_have_text("확인 필요")
            expect(field_button(page,"amount")).to_contain_text("후보 충돌")
            assert download(page)["fields"]["amount"] is None
            nodes.last.click()
            check_pair(page,"amount",gold,int(nodes.last.get_attribute("data-line")))
        if screenshots and kind == "mobile":
            save_screen(page, folder, "after-conflict-mobile" if case_id=="conflicting-amounts" else "after-photo-mobile")
    if case_id=="normal-form" and screenshots and kind=="desktop":
        save_screen(page,folder,"after-normal-desktop")
    return rows


def without_time(result):
    return {key: value for key, value in result.items() if key != "timing"}


def assert_empty(page):
    expect(page.locator("#boxes .selected")).to_have_count(0)
    expect(page.locator("#crop")).to_be_hidden()
    expect(page.locator("#save")).to_be_hidden()


def stale_results(browser, url):
    page=create_page(browser,"desktop")
    page.goto(url)
    expect(page.locator("#badge")).to_have_text("저장된 결과")
    select=page.locator("#case-select")
    # Hold only an unvisited case response, then allow the user's newer choice to win.
    held=[]
    pattern="**/cases/normal-form.json"
    page.route(pattern, lambda route: held.append(route))
    select.select_option("normal-form")
    page.wait_for_timeout(100)
    assert len(held)==1
    select.select_option("missing-date")
    expect(page.locator("#badge")).to_have_text("저장된 결과")
    held[0].continue_()
    page.wait_for_timeout(250)
    expect(select).to_have_value("missing-date")
    assert download(page)["fields"]==EXPECTED["missing-date"]
    page.unroute(pattern)
    # Rapid request with an unreachable example, then a working saved example.
    page.route("**/cases/conflicting-amounts.json", lambda route: route.fulfill(status=503,body="Unavailable"))
    select.select_option("conflicting-amounts")
    expect(page.locator("#badge")).to_have_text("실행 오류")
    assert_empty(page)
    page.unroute("**/cases/conflicting-amounts.json")
    select_case(page,"discount-photo")
    assert download(page)["fields"]==EXPECTED["discount-photo"]
    # Simulate a denied cold-engine asset fetch. The last stored output must
    # disappear, and releasing the asset must allow a fresh local OCR run.
    page.route("**/vendor/tesseract.min.js", lambda route: route.fulfill(status=503,body="Unavailable"))
    page.locator("#run-case").click()
    expect(page.locator("#badge")).to_have_text("실행 오류")
    expect(page.locator("#save")).to_be_disabled()
    expect(page.locator("#crop")).to_be_hidden()
    expect(page.locator("#boxes .selected")).to_have_count(0)
    page.unroute("**/vendor/tesseract.min.js")
    page.locator("#run-case").click()
    expect(page.locator("#badge")).to_have_text("분석 완료",timeout=120000)
    assert download(page)["fields"]==EXPECTED["discount-photo"]
    page.close()
    return {"late_saved_response":"newer case retained",
            "case_http_503":"old export, crop and box cleared; retry succeeded",
            "cold_engine_http_503":"stale export disabled, crop and box cleared; real OCR retry succeeded"}


def verify_served_assets(page):
    paths=("index.html","app.js","live.css","evidence-view.js","pipeline.js","photo.js",
           "assets.json","cases/manifest.json")
    hashes=page.evaluate("""async paths => Object.fromEntries(await Promise.all(paths.map(async path=>{
      const response=await fetch(path,{cache:'no-store'});
      if (!response.ok) throw Error(path+' HTTP '+response.status);
      const digest=await crypto.subtle.digest('SHA-256',await response.arrayBuffer());
      const hash=Array.from(new Uint8Array(digest), b=>b.toString(16).padStart(2,'0')).join('');
      return [path,hash];
    })))""",paths)
    for name,digest in hashes.items():
        expected=hashlib.sha256((ROOT / "demo/live" / name).read_bytes()).hexdigest()
        assert digest==expected, f"Served bytes differ from tested source: {name} {digest} != {expected}"
    return hashes


def after(browser, url, folder, label):
    manifest=json.loads((ROOT / "demo/live/cases/manifest.json").read_text())
    report={"browser":browser.version,"label":label,"live_url":url if label=="hosted" else "loopback HTTP",
            "cases":{},"simultaneous_visibility":"Unscrolled after click. Same viewport: original image, original selected box, field value, enlarged crop. DOM rect edge subdivisions with hit testing.",
            "runtime":"Tesseract.js Korean OCR and ONNX Runtime Web WASM"}
    for kind in SIZES:
        page=create_page(browser,kind)
        requests=[]; errors=[]
        page.context.on("request",lambda r:requests.append((r.method,r.url)))
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.goto(url)
        expect(page.locator("#badge")).to_have_text("저장된 결과")
        expect(page.locator("#case-select")).to_have_value(manifest["default"])
        page.locator("#source-image").evaluate("im=>im.decode()")
        expect(page.locator("#result-origin")).to_contain_text("저장된 분석")
        assert not any("/vendor/" in address for _,address in requests)
        if kind=="desktop":
            report["served_sha256_matching_local"]=verify_served_assets(page)
        if label=="local":
            save_screen(page,folder,"after-"+kind)
        report["cases"][kind]={"initial_view":geometry(page,"amount"),"saved":[],"fresh":[]}
        device = report["cases"][kind]
        for repeat in range(2 if kind=="desktop" else 1):
            for case in manifest["cases"]:
                case_id=case["id"]
                sample = json.loads((ROOT/"demo/live"/case["result"]).read_text())
                select_case(page,case_id)
                assert download(page)==sample
                device["saved"].append(case_id)
                start_progress_trace(page)
                page.locator("#run-case").click()
                expect(page.locator("#badge")).to_have_text("분석 완료",timeout=120000)
                expect(page.locator("#result-origin")).to_contain_text("방금 실행한 분석")
                pred=download(page)
                assert pred["fields"]==EXPECTED[case_id],pred
                assert without_time(pred)==without_time(sample),case_id
                readings=review_case(page,case,pred,kind,folder,label=="local" and repeat==0)
                entry={"case":case_id,"repeat":repeat+1,"fields":pred["fields"],"warnings":pred["warnings"],"ocr_rows":len(pred["regions"])}
                if repeat==0:
                    device.setdefault("selection_geometry",{})[case_id]=readings
                if not device["fresh"]:
                    trace=page.evaluate("window.progressTrace")
                    assert len(trace)>=4 and any(e["value"] is not None for e in trace),trace
                    badges={e["badge"] for e in trace}
                    assert {"준비 중","모델 준비","사진 OCR","줄 분류","분석 완료"} <= badges,trace
                    device["cold_progress_trace"]=trace
                    assets=sorted({address.split("/")[-1] for _,address in requests if "/vendor/" in address})
                    assert "layout.onnx" in assets and "tesseract.min.js" in assets,assets
                    device["cold_engine_requested"]=assets
                device["fresh"].append(entry)
        if kind=="mobile":
            page.set_viewport_size({"width":360,"height":640})
            select_case(page,"discount-photo")
            small={}
            gold=json.loads((ROOT/"demo/live/cases/discount-photo.json").read_text())
            for field,index in gold["evidence"].items():
                field_button(page,field).click()
                small[field]=check_pair(page,field,gold,index)
            device["360x640"]=small
            device["additional_viewports"]={}
            for width,height in ((844,390),(1280,720)):
                page.set_viewport_size({"width":width,"height":height})
                small={}
                for field,index in gold["evidence"].items():
                    field_button(page,field).click()
                    small[field]=check_pair(page,field,gold,index)
                device["additional_viewports"][f"{width}x{height}"]=small
                if label=="local" and width==844:
                    save_screen(page,folder,"after-landscape")
        bad_requests=[m for m,address in requests if address.startswith(("http:","https:")) and m!="GET"]
        assert not errors and not bad_requests,(errors,bad_requests)
        page.close()
    report["stale"]=stale_results(browser,url)
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, help="Directory of the old deployed static site")
    parser.add_argument("--url", help="Absolute deployment URL ending in /live/")
    parser.add_argument("--screens", type=Path, default=SCREEN_DIR)
    parser.add_argument("--label", choices=("local","hosted"), default="local")
    parser.add_argument("--chromium", default="/usr/bin/chromium")
    args=parser.parse_args()
    args.screens.mkdir(exist_ok=True, parents=True)
    with local_demo(args.before) if not args.url else contextlib.nullcontext(args.url) as url:
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path=args.chromium, args=["--no-sandbox"])
            try:
                if args.before:
                    report = before(b, url, args.screens)
                    name = "before"
                else:
                    report = after(b, url, args.screens, args.label)
                    name = args.label
                (args.screens / (name+".json")).write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n")
                print("Verified", name, sorted(report["cases"]), flush=True)
            finally:
                b.close()


if __name__ == "__main__":
    main()
