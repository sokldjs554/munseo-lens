"""Build the public reviewer, source-linked evidence pages and downloadable Git release."""
import argparse
import hashlib
import html
import json
from pathlib import Path
import re
import shutil
import subprocess
from urllib.parse import urlsplit
from markdown import markdown

ROOT = Path(__file__).resolve().parents[1]
STYLE = """
*{box-sizing:border-box}body{margin:0;color:#1b2030;background:#faf9f4;font:17px/1.72 system-ui,sans-serif;word-break:keep-all;overflow-wrap:anywhere}
main{max-width:1060px;margin:auto;padding:38px clamp(18px,5vw,65px) 80px}h1,h2{line-height:1.24;letter-spacing:-.055em}h1{font-size:clamp(2.3rem,5vw,3.5rem);margin:1rem 0}h2{margin:2.75rem 0 .75rem;padding-top:1rem;border-top:1px solid #c7c8c1;color:#202137;font-size:1.65rem}p{margin:1rem 0}
a{color:#3637b5;text-underline-offset:.2em}a:hover{color:#ac4118}code,pre{background:#efeee8;border-radius:3px}pre{overflow:auto;padding:15px;line-height:1.5;font-size:14px;overflow-wrap:normal}table{border-collapse:collapse;font-size:.92rem;width:100%}.scroll{overflow-x:auto}th,td{text-align:left;padding:10px 9px;border-bottom:1px solid #d5d2c8}th{color:#252568;background:#eeedf8}nav{background:#fffefa;border-bottom:1px solid #d4d2c9;padding:14px 5vw;display:flex;gap:18px;align-items:center;flex-wrap:wrap}nav strong{font-size:19px}nav a{font-size:14px;font-weight:650;text-decoration:none}.downloads{display:flex;flex-wrap:wrap;gap:14px;margin:2rem 0}img{max-width:100%}footer{border-top:1px solid #d4d2c9;padding-top:16px;color:#585b65;font-size:.9rem}
"""


def git(*args):
    return subprocess.check_output(["git","-C",str(ROOT),*args], text=True).strip()


def mapped(rel):
    if rel == Path("REPORT.md"):
        return Path("report.html")
    if rel.suffix == ".md":
        return rel.with_suffix(".html")
    if rel.suffix == ".py" or rel.name == "LICENSE":
        return rel.with_name(rel.name + ".html")
    if (ROOT / rel).is_dir():
        return rel / "index.html"
    return rel


def build(out, version):
    tracked = [Path(p) for p in git("ls-files").splitlines()]
    revision = git("rev-parse","HEAD")
    if git("rev-parse",version) != revision or git("status","--porcelain"):
        raise ValueError("Build the clean commit matching the supplied release tag.")
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise ValueError("Use an empty output directory.")
    for name, metadata in json.loads((ROOT / "demo/live/assets.json").read_text()).items():
        path = ROOT / "demo/live/vendor" / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != metadata["sha256"]:
            raise ValueError(f"Prepare pinned browser dependencies first: {name}")

    def write_page(rel, title, body):
        path = out / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        navigation = '<nav><strong>문서렌즈</strong><a href="/live/">영수증 검수</a><a href="/compare.html">모델별 비교</a><a href="/report.html">실험 보고서</a><a href="/munseo-lens.zip" download>소스 ZIP</a><a href="/munseo-lens.bundle" download>Git 이력</a></nav>'
        page = f'<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(title)} · 문서렌즈</title><style>{STYLE}</style>{navigation}<main>{body}<footer>문서렌즈 {html.escape(version)} · 원본 커밋 <code>{revision[:12]}</code></footer></main></html>'
        path.write_text(page,encoding="utf-8")

    def map_link(match, src):
        link = html.unescape(match[1])
        url = urlsplit(link)
        if url.scheme or not url.path or url.path.startswith("/"):
            return match[0]
        target = (ROOT / src.parent / url.path).resolve()
        if not target.exists():
            raise ValueError(f"Broken link in {src}: {link}")
        rel = target.relative_to(ROOT)
        if rel.parts[0] == "demo":
            name = "/"+"/".join(rel.parts[1:])
        else:
            name = "/"+str(mapped(rel))
        if url.query:
            name += "?"+url.query
        if url.fragment:
            name += "#"+url.fragment
        return 'href="'+html.escape(name,quote=True)+'"'

    for rel in tracked:
        src = ROOT / rel
        if rel.parts[0] == "demo":
            continue
        if rel.suffix == ".md":
            body = markdown(src.read_text(), extensions=["tables","fenced_code"])
            body = re.sub('href="([^"]*)"', lambda m:map_link(m,rel),body)
            body = body.replace("<table>",'<div class="scroll"><table>').replace("</table>","</table></div>")
            write_page(mapped(rel),src.read_text().splitlines()[0].lstrip("# "),body)
        elif rel.suffix == ".py" or rel.name == "LICENSE":
            title = html.escape(str(rel))
            write_page(mapped(rel),str(rel),f"<h1>{title}</h1><pre>"+html.escape(src.read_text())+"</pre>")
        elif (rel.parts[0] in ("experiments","docs","models") or rel == Path("data/manifest.json")):
            path = out / rel
            path.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(src,path)
    weights = sorted((ROOT/"models").iterdir())
    write_page(Path("models/index.html"),"모델 가중치","<h1>모델 가중치</h1><ul>"+ "".join(f'<li><a href="{p.name}">{p.name}</a> · {p.stat().st_size:,} B</li>' for p in weights)+"</ul>")
    shutil.copytree(ROOT/"demo",out,dirs_exist_ok=True,ignore=shutil.ignore_patterns("__pycache__"))
    git("archive","--format=zip","--prefix=munseo-lens/","--output="+str(out/"munseo-lens.zip"),revision)
    git("bundle","create",str(out/"munseo-lens.bundle"),"--branches","--tags")
    return revision


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    p.add_argument("--tag",required=True)
    args = p.parse_args()
    print(build(args.output.resolve(),args.tag))
