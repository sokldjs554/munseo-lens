"""Compare files served over HTTP with the manifest from an independently built release."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import hashlib
import json
from pathlib import Path, PurePosixPath
import subprocess
from urllib.parse import quote, urlsplit


def fetch_record(url):
    digest = hashlib.sha256()
    size = 0
    command = ["curl", "--fail", "--silent", "--show-error", "--location",
               "--max-time", "45", "--proto", "=http,https", "--", url]
    with subprocess.Popen(command, stdout=subprocess.PIPE) as transfer:
        for block in iter(lambda: transfer.stdout.read(256 * 1024), b""):
            size += len(block)
            digest.update(block)
        if transfer.wait() != 0:
            raise OSError(f"curl exited with status {transfer.returncode}")
    return {"bytes": size, "sha256": digest.hexdigest()}


def check_file(item, *, site):
    name, expected = item
    path = PurePosixPath(name)
    if (not path.parts or path.is_absolute() or ".." in path.parts or
            path.as_posix() != name or "\\" in name):
        raise ValueError(f"Invalid release path: {name}")
    try:
        actual = fetch_record(site + "/" + quote(name, safe="/"))
    except OSError as error:
        raise ValueError(f"Unable to read {name}: {error}") from error
    if actual != expected:
        raise ValueError(f"Mismatch for {name}: expected {expected}, received {actual}")
    return actual["bytes"]


def verify(site, manifest_path):
    location = urlsplit(site)
    if location.scheme not in {"http", "https"} or not location.netloc or location.query or location.fragment:
        raise ValueError("Provide an HTTP(S) site root with no query or fragment.")
    site = site.rstrip("/")
    payload = manifest_path.read_bytes()
    manifest = json.loads(payload)
    if manifest["schema_version"] != 1 or not manifest.get("files"):
        raise ValueError("An independently built release manifest is required.")
    record = {"bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}
    check = partial(check_file, site=site)
    check(("release.json", record))
    with ThreadPoolExecutor(max_workers=6) as pool:
        byte_count = sum(pool.map(check, manifest["files"].items()))
    return {"site": site, "tag": manifest["tag"], "commit": manifest["commit"],
            "manifest_sha256": record["sha256"], "verified_files_excluding_manifest": len(manifest["files"]),
            "verified_bytes_excluding_manifest": byte_count}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", help="Root URL, e.g. http://localhost:8080")
    parser.add_argument("manifest", type=Path, help="release.json produced by scripts/build_release.py")
    args = parser.parse_args()
    print(json.dumps(verify(args.site, args.manifest), indent=2))
