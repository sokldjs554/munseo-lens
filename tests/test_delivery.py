from functools import partial
import hashlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Thread

import pytest

from scripts.verify_delivery import verify


def test_detects_changed_served_file_with_unchanged_manifest(tmp_path):
    content = b"digits 15000"
    (tmp_path / "case.txt").write_bytes(content)
    manifest = tmp_path / "release.json"
    manifest.write_text(json.dumps({"schema_version": 1, "tag": "v1", "commit": "example",
                                    "files": {"case.txt": {"bytes": len(content),
                                              "sha256": hashlib.sha256(content).hexdigest()}}}))
    handler = partial(SimpleHTTPRequestHandler, directory=str(tmp_path))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        site = f"http://127.0.0.1:{server.server_port}"
        try:
            assert verify(site, manifest)["verified_bytes_excluding_manifest"] == len(content)
            (tmp_path / "case.txt").write_bytes(b"digits 18000")
            with pytest.raises(ValueError, match="Mismatch for case.txt"):
                verify(site, manifest)
        finally:
            server.shutdown()
            thread.join()
