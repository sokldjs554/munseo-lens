"""Package the saved research spread as one offline HTML file for a private review."""
import argparse
import base64
from html import unescape
import json
import mimetypes
from pathlib import Path
import re
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "demo/columns"


def uri(path):
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def local(value):
    url = urlsplit(unescape(value))
    if url.scheme or url.netloc or not url.path:
        return None
    path = (ROOT / url.path.lstrip("/") if url.path.startswith("/") else APP / url.path).resolve()
    if not path.is_relative_to(ROOT):
        raise ValueError(f"Resource outside checkout: {value}")
    return path


def pack(output):
    html = (APP / "index.html").read_text()
    css = (APP / "columns.css").read_text()
    css = re.sub(r'url\(\s*["\']?([^)"\']+)["\']?\s*\)', lambda m: f'url("{uri(local(m[1]))}")', css)
    html = re.sub(r'<link\b[^>]+href="\./columns.css"[^>]*>', lambda _: f"<style>{css}</style>", html)
    js_files = re.findall(r'<script\b[^>]*src="([^"]+)"[^>]*></script>', html)
    scripts = [local(s).read_text() for s in js_files]
    html = re.sub(r'<script\b[^>]*src="[^"]+"[^>]*></script>', '', html)
    assets = {}
    def include(path):
        if not path or not path.is_file():
            raise FileNotFoundError(path)
        key = "/" + path.relative_to(ROOT).as_posix()
        if key not in assets:
            assets[key] = uri(path)
    for value in re.findall(r'href="([^"]+)"', html):
        path = local(value)
        if path:
            include(path)
    def image(match):
        path = local(match[2])
        return f'{match[1]}src="{uri(path)}"' if path else match[0]
    html = re.sub(r'(<img\b[^>]*?\s)src="([^"]+)"', image, html)
    corpus = ROOT / 'experiments/columns/corpus'
    for page in json.loads((corpus / 'test.json').read_text()):
        include(corpus / page["image"])
    # The explorer additionally emits links from packed result records.
    for folder in ('experiments/columns/results','experiments/columns/runs'):
        for path in (ROOT / folder).rglob('*.json'):
            include(path)
    for path in (ROOT / "experiments/columns").glob("*.json"):
        include(path)
    for name in ("OFL-numerals.txt", "OFL-editorial.txt", "NOTICE.txt"):
        include(ROOT / "demo/live/type" / name)
    for path in (corpus/'input-lock.json', corpus/'test.json',
                 ROOT/'experiments/unseen_forms/images/new-settlement-01-clean.png'):
        include(path)
    # Blob URLs also allow opening raw JSON on browsers that block data: navigation.
    prep = """
const columnAssets = ASSET_PAYLOAD;
const columnUrls = new Map();
window.columnAsset = (relative) => {
  const key = new URL(relative, 'https://preview.invalid/demo/columns/').pathname;
  if (!Object.hasOwn(columnAssets, key)) return relative;
  if (!columnUrls.has(key)) {
    const [header, encoded] = columnAssets[key].split(',');
    const bytes = Uint8Array.from(atob(encoded), c => c.charCodeAt(0));
    columnUrls.set(key, URL.createObjectURL(new Blob([bytes], {type: header.slice(5, -7)})));
  }
  return columnUrls.get(key);
};
for (const a of document.querySelectorAll('a[href]')) {
  const raw = a.getAttribute('href');
  if (raw && !raw.startsWith('#')) a.href = window.columnAsset(raw);
}
""".replace("ASSET_PAYLOAD", json.dumps(assets, separators=(',',':')))
    payload = "\n".join("<script>" + s.replace("</script", "<\\/script") + "</script>" for s in [prep,*scripts])
    output.write_text(html.replace("</body>", payload + "\n</body>"), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    pack(parser.parse_args().output)
