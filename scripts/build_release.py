"""Build the public reviewer, source-linked evidence pages and downloadable Git release."""
import argparse
import hashlib
import html
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile
from markdown import markdown

ROOT = Path(__file__).resolve().parents[1]
STYLE = """
*{box-sizing:border-box}body{margin:0;color:#1b2030;background:#faf9f4;font:17px/1.72 system-ui,sans-serif;word-break:keep-all;overflow-wrap:anywhere}
main{max-width:1060px;margin:auto;padding:38px clamp(18px,5vw,65px) 80px}h1,h2{line-height:1.24;letter-spacing:-.055em}h1{font-size:clamp(2.3rem,5vw,3.5rem);margin:1rem 0}h2{margin:2.75rem 0 .75rem;padding-top:1rem;border-top:1px solid #c7c8c1;color:#202137;font-size:1.65rem}p{margin:1rem 0}
a{color:#3637b5;text-underline-offset:.2em}a:hover{color:#ac4118}code,pre{background:#efeee8;border-radius:3px}pre{overflow:auto;padding:15px;line-height:1.5;font-size:14px;overflow-wrap:normal}table{border-collapse:collapse;font-size:.92rem;width:100%}.scroll{overflow-x:auto}th,td{text-align:left;padding:10px 9px;border-bottom:1px solid #d5d2c8}th{color:#252568;background:#eeedf8}nav{background:#fffefa;border-bottom:1px solid #d4d2c9;padding:14px 5vw;display:flex;gap:18px;align-items:center;flex-wrap:wrap}nav strong{font-size:19px}nav a{font-size:14px;font-weight:650;text-decoration:none}.downloads{display:flex;flex-wrap:wrap;gap:14px;margin:2rem 0}img{max-width:100%}footer{border-top:1px solid #d4d2c9;padding-top:16px;color:#585b65;font-size:.9rem}
"""


def git(repo, *args):
    result = subprocess.check_output(
        ["git", "-C", str(repo), *args], text=True, env={**os.environ, "TZ": "UTC"}
    )
    return result.strip()


def file_record(path):
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return {"bytes": path.stat().st_size, "sha256": digest}


def write_bundle(repo, work, output, tag, commit):
    # A bundle of --branches --tags lacks HEAD; clone may create an empty
    # checkout. Publish only the release lineage, including older version tags
    # used by the historical experiment scripts.
    bare = work / "release.git"
    git(work, "init", "--quiet", "--bare", "--initial-branch=main", str(bare))
    tags = set(git(repo, "tag", "--merged", commit, "--list", "v[0-9]*").splitlines())
    tags.add(tag)
    refs = [f"refs/tags/{name}" for name in sorted(tags)]
    git(bare, "fetch", "--quiet", "--no-tags", str(repo), *(f"{ref}:{ref}" for ref in refs))
    git(bare, "update-ref", "refs/heads/main", commit)
    # Recompress reachable objects in one thread so a clone's previous pack
    # layout or the developer's parallel packing settings cannot alter bytes.
    git(bare, "-c", "pack.compression=6", "-c", "pack.threads=1",
        "repack", "-a", "-d", "-f", "-F")
    git(bare, "-c", "pack.threads=1", "bundle", "create", "--version=2", str(output),
        "HEAD", "refs/heads/main", *refs)
    return sorted(tags)


def mapped(rel, source):
    if rel == Path("REPORT.md"):
        return Path("report.html")
    if rel.suffix == ".md":
        return rel.with_suffix(".html")
    if rel.suffix == ".py" or rel.name == "LICENSE":
        return rel.with_name(rel.name + ".html")
    if (source / rel).is_dir():
        return rel / "index.html"
    return rel


def render_site(source, repo, out, version, commit):
    def write_page(rel, title, body):
        path = out / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        navigation = ('<nav><strong>문서렌즈</strong><a href="/live/">영수증 검수</a>'
                      '<a href="/compare.html">모델별 비교</a><a href="/report.html">실험 보고서</a>'
                      '<a href="/munseo-lens.zip" download>소스 ZIP</a>'
                      '<a href="/munseo-lens.bundle" download>Git 이력</a>'
                      '<a href="/release.json">릴리스 정보</a></nav>')
        page = f'<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(title)} · 문서렌즈</title><style>{STYLE}</style>{navigation}<main>{body}<footer>문서렌즈 {html.escape(version)} · 원본 커밋 <code>{commit[:12]}</code></footer></main></html>'
        path.write_text(page, encoding="utf-8")

    def map_link(match, src):
        link = html.unescape(match[1])
        url = urlsplit(link)
        if url.scheme or url.netloc or not url.path or url.path.startswith("/"):
            return match[0]
        target = (source / src.parent / unquote(url.path)).resolve()
        if not target.is_relative_to(source) or not target.exists():
            raise ValueError(f"Broken source link in {src}: {link}")
        rel = target.relative_to(source)
        public = Path(*rel.parts[1:]) if rel.parts[0] == "demo" else mapped(rel, source)
        return 'href="' + html.escape(url._replace(path="/" + public.as_posix()).geturl(), quote=True) + '"'

    # source is extracted from the downloadable archive, never the worktree.
    for src in sorted(source.rglob("*")):
        if not src.is_file():
            continue
        rel = src.relative_to(source)
        if rel == Path("demo/release.json"):
            if json.loads(src.read_text(encoding="utf-8")) != {"schema_version": 1, "development": True}:
                raise ValueError("Invalid development release.json sentinel")
            continue
        if rel.parts[0] == "demo":
            dest = out / Path(*rel.parts[1:])
        elif rel.suffix == ".md":
            content = src.read_text(encoding="utf-8")
            body = markdown(content, extensions=["tables", "fenced_code"])
            body = re.sub('href="([^"]*)"', lambda m: map_link(m, rel), body)
            body = body.replace("<table>", '<div class="scroll"><table>').replace("</table>", "</table></div>")
            write_page(mapped(rel, source), content.splitlines()[0].lstrip("# "), body)
            continue
        elif rel.suffix == ".py" or rel.name == "LICENSE":
            title = html.escape(rel.as_posix())
            body = f"<h1>{title}</h1><pre>{html.escape(src.read_text(encoding='utf-8'))}</pre>"
            write_page(mapped(rel, source), rel.as_posix(), body)
            continue
        elif rel.parts[0] in ("experiments", "docs", "models") or rel == Path("data/manifest.json"):
            dest = out / rel
        else:
            continue
        if dest.exists():
            raise ValueError(f"Two sources target {dest.relative_to(out)}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)

    # This ignored directory is the only build input outside the Git archive.
    # Copy only the files named by the pinned manifest and verify copied bytes.
    runtime_dir = Path("demo/live/vendor")
    metadata = json.loads((source / "demo/live/assets.json").read_text(encoding="utf-8"))
    for name, expected in metadata.items():
        if name in ("", ".", "..") or Path(name).name != name:
            raise ValueError(f"Invalid runtime filename: {name!r}")
        dest = out / "live/vendor" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        candidate = repo / runtime_dir / name
        if not candidate.is_file():
            raise ValueError(f"Prepare pinned browser dependency: {name}")
        shutil.copyfile(candidate, dest)
        if file_record(dest) != expected:
            raise ValueError(f"Browser dependency differs from tag: {name}")

    weights = sorted(p for p in (source / "models").iterdir() if p.is_file())
    links = "".join(f'<li><a href="{html.escape(p.name, quote=True)}">{html.escape(p.name)}</a> · {p.stat().st_size:,} B</li>' for p in weights)
    write_page(Path("models/index.html"), "모델 가중치", "<h1>모델 가중치</h1><ul>" + links + "</ul>")


class SiteLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []

    def handle_starttag(self, tag, attrs):
        self.urls.extend(value for name, value in attrs if name in ("href", "src") and value)


def verify_links(out):
    for path in sorted(out.rglob("*.html")):
        links = SiteLinks()
        links.feed(path.read_text(encoding="utf-8"))
        for link in links.urls:
            url = urlsplit(link)
            if url.scheme or url.netloc or not url.path:
                continue
            name = unquote(url.path)
            target = ((out / name.lstrip("/")) if name.startswith("/") else path.parent / name).resolve()
            if target.is_dir():
                target /= "index.html"
            if not target.is_relative_to(out) or not target.is_file():
                raise ValueError(f"Unpublished link in {path.relative_to(out)}: {link}")


def build(out, version, *, root=ROOT):
    repo = Path(root).resolve()
    out = Path(out).resolve()
    tag_ref = "refs/tags/" + version
    git(repo, "check-ref-format", tag_ref)
    # Require a real ref and peel an annotated tag to its commit.
    git(repo, "show-ref", "--verify", "--quiet", tag_ref)
    commit = git(repo, "rev-parse", "--verify", tag_ref + "^{commit}")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise ValueError("Use an empty output directory.")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        work = Path(temp)
        staged = work / "site"
        staged.mkdir()
        archive = staged / "munseo-lens.zip"
        git(repo, "archive", "--format=zip", "-6", "--prefix=munseo-lens/",
            "--output=" + str(archive), commit)
        with ZipFile(archive) as zipped:
            zipped.extractall(work)
        render_site(work / "munseo-lens", repo, staged, version, commit)
        tags = write_bundle(repo, work, staged / "munseo-lens.bundle", version, commit)
        if (staged / "release.json").exists():
            raise ValueError("release.json is reserved for generated release metadata")
        files = {p.relative_to(staged).as_posix(): file_record(p)
                 for p in sorted(staged.rglob("*")) if p.is_file()}
        manifest = {"schema_version": 1, "tag": version, "commit": commit, "branch": "main",
                    "bundle_tags": tags, "files": files}
        (staged / "release.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
                                             encoding="utf-8")
        verify_links(staged)
        staged.replace(out)
    return commit


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--tag", required=True)
    args = parser.parse_args()
    print(build(args.output, args.tag))
