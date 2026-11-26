"""Compare the first viewport of two saved review sites at identical CSS pixel sizes."""
import argparse
import hashlib
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

from browser_review import open_view


VIEWPORTS = ((360, 800), (390, 844), (768, 900), (1024, 900), (1440, 900))

# Partition the image at every DOM rectangle edge. Hit testing each resulting cell
# respects scroll clipping, sticky toolbars and stacking; the outer paper alone
# can overstate the area that the reviewer can actually read.
MEASURE = """() => {
  const image = document.querySelector('#document-image');
  const r = image.getBoundingClientRect();
  const x = new Set([Math.max(r.left, 0), Math.min(r.right, innerWidth)]);
  const y = new Set([Math.max(r.top, 0), Math.min(r.bottom, innerHeight)]);
  for (const node of document.querySelectorAll('body *')) {
    const b = node.getBoundingClientRect();
    if (!b.width || !b.height) continue;
    for (const edge of [b.left, b.right]) if (edge > r.left && edge < r.right && edge > 0 && edge < innerWidth) x.add(edge);
    for (const edge of [b.top, b.bottom]) if (edge > r.top && edge < r.bottom && edge > 0 && edge < innerHeight) y.add(edge);
  }
  const xx = [...x].sort((a,b) => a-b), yy = [...y].sort((a,b) => a-b);
  let area = 0, bare = 0, maxSpan = 0, centerSpan = 0;
  const visible = new Set();
  const midY = (Math.max(0,r.top) + Math.min(innerHeight,r.bottom)) / 2;
  if (r.left < innerWidth && r.top < innerHeight && r.right > 0 && r.bottom > 0) {
    for (let j=1;j<yy.length;j++) {
      let span = 0;
      const center = (yy[j-1] + yy[j]) / 2;
      for (let i=1;i<xx.length;i++) {
        const edge = xx[i]-xx[i-1];
        const top = document.elementFromPoint((xx[i-1]+xx[i])/2,center);
        const box = top?.closest('button.box');
        const onImage = top === image || !!box;
        if (onImage) {
          const cell = edge*(yy[j]-yy[j-1]);
          area += cell;
          if (box) visible.add(box); else bare += cell;
          span += edge;
          maxSpan = Math.max(maxSpan, span);
          if (yy[j-1] <= midY && yy[j] >= midY) {
            centerSpan = Math.max(centerSpan, span);
          }
        } else {
          span = 0;
        }
      }
    }
  }
  const round = n => +n.toFixed(1);
  return {
    viewport_css_px: [innerWidth, innerHeight], document_id: document.querySelector('#document-select').value,
    rendered_image_width_css_px: round(r.width), rendered_image_height_css_px: round(r.height), image_top_css_px: round(r.top),
    visible_midline_width_css_px: round(centerSpan), max_visible_row_width_css_px: round(maxSpan),
    visible_paper_area_css_px2: Math.round(area), visible_paper_viewport_pct: round(100*area/(innerWidth*innerHeight)),
    visible_share_of_whole_paper_pct: round(100*area/(r.width*r.height)),
    paper_outside_annotation_boxes_css_px2: Math.round(bare), visible_annotation_boxes: visible.size,
    horizontal_page_overflow: document.documentElement.scrollWidth > innerWidth
  };
}"""


def capture(browser, folder, outdir, prefix, url="https://review.test/"):
    rows = []
    for width, height in VIEWPORTS:
        page = open_view(browser, folder, url, mobile=width < 500)
        page.set_viewport_size({"width": width, "height": height})
        page.locator("#document-image").evaluate("image => image.decode()")
        page.evaluate("document.fonts.ready")
        page.evaluate("new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")
        row = page.evaluate(MEASURE)
        assert row["document_id"] == "studio-statement", row
        assert not row["horizontal_page_overflow"], row
        rows.append(row)
        captures = {1440: "before.png", 390: "before-mobile.png"} if prefix == "before" else {1440: "desktop.png", 390: "mobile.png"}
        if width in captures:
            page.screenshot(path=str(outdir / captures[width]), animations="disabled")
        page.close()
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path)
    parser.add_argument("--after", type=Path)
    parser.add_argument("--output", type=Path, default=Path("docs/screens"))
    parser.add_argument("--chromium")
    args = parser.parse_args()
    if not (args.before or args.after):
        parser.error("Provide --before and/or --after")
    args.output.mkdir(parents=True, exist_ok=True)
    dest = args.output / "viewport-measurements.json"
    data = json.loads(dest.read_text()) if dest.exists() else {}
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=args.chromium)
        data.update(chromium=browser.version, device_scale_factor=1,
                    method="Default document/zoom, page top, CSS pixels. Rectangle-edge cells hit-tested at midpoints. Paper includes its OCR annotations and excludes unrelated occluding UI. Midline is the horizontal centerline of the viewport-clipped image. Counts include only boxes hit on visible paper. No evaluator interaction beforehand.")
        for key in ("before", "after"):
            folder = getattr(args, key)
            if folder:
                data[key] = capture(browser, folder.resolve(), args.output, key)
                hashes = {}
                entry = "compare.html" if (folder / "compare.html").is_file() else "index.html"
                for name in (entry, "review.js", "style.css", "showcase/studio-statement.png"):
                    hashes[name] = hashlib.sha256((folder / name).read_bytes()).hexdigest()
                data.setdefault("source_sha256", {})[key] = hashes
        browser.close()
    if "before" in data and "after" in data:
        a = next(r for r in data["before"] if r["viewport_css_px"] == [1440, 900])
        b = next(r for r in data["after"] if r["viewport_css_px"] == [1440, 900])
        data["desktop_change"] = {
            "midline_width_css_px": round(b["visible_midline_width_css_px"] - a["visible_midline_width_css_px"], 1),
            "paper_area_ratio": round(b["visible_paper_area_css_px2"] / a["visible_paper_area_css_px2"], 2),
            "visible_annotation_box_delta": b["visible_annotation_boxes"] - a["visible_annotation_boxes"],
        }
        assert data["desktop_change"]["midline_width_css_px"] > 0, "Document did not become wider on desktop"
        assert data["desktop_change"]["visible_annotation_box_delta"] < 0, "Default canvas retained all overlays"
    dest.write_text(json.dumps(data, indent=2) + "\n")
    print(json.dumps(data, indent=2))


if __name__ == "__main__":
    main()
