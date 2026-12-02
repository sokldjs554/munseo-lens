"""Serve the research spread with optional real CPU inference on its disclosed example."""
import argparse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
from threading import Lock
import time
from urllib.parse import unquote, urlsplit

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
ENTRY = ROOT / "demo/columns/index.html"
EXAMPLE = ROOT / "experiments/unseen_forms/images/new-settlement-01-clean.png"
METHODS = ("baseline", "data", "columns", "both")


class ResearchServer(ThreadingHTTPServer):
    def __init__(self, address):
        self.readers = {}
        self.model_lock = Lock()
        super().__init__(address, ResearchRequest)

    def read_example(self, method):
        from experiments.columns.infer import ColumnReader
        with self.model_lock:
            start = time.perf_counter()
            if method not in self.readers:
                self.readers[method] = ColumnReader(method)
            with Image.open(EXAMPLE) as image:
                prediction = self.readers[method].predict(image)
            elapsed = time.perf_counter() - start
        return {**prediction, "method": method, "server_ms": round(1000 * elapsed, 2)}


class ResearchRequest(BaseHTTPRequestHandler):
    def respond(self, status, data, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def json(self, status, payload):
        self.respond(status, json.dumps(payload, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def do_GET(self):
        route = unquote(urlsplit(self.path).path)
        if route in ("/", "/demo/columns"):
            self.send_response(HTTPStatus.SEE_OTHER)
            self.send_header("Location", "/demo/columns/")
            self.end_headers()
            return
        if route == "/demo/columns/":
            path = ENTRY
        else:
            path = (ROOT / route.lstrip("/")).resolve()
        if path == ENTRY:
            page = ENTRY.read_text().replace("<head>", "<head><script>window.COLUMN_LIVE=true;</script>", 1)
            self.respond(200, page.encode(), "text/html; charset=utf-8")
            return
        public = (ROOT / "demo", ROOT / "experiments/columns", ROOT / "experiments/unseen_forms",
                  ROOT / "docs", ROOT / "data", ROOT / "models", ROOT / "experiments/forms",
                  ROOT / "experiments/learned_kie")
        allowed = any(path.is_relative_to(folder) for folder in public) or path in (ROOT/"README.md", ROOT/"REPORT.md")
        if not allowed or not path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        mime = mimetypes.guess_type(path)[0] or "application/octet-stream"
        self.respond(200, path.read_bytes(), mime)

    def do_POST(self):
        if self.path != "/api/columns/read":
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 1024:
                raise ValueError("invalid length")
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict) or body.keys() - {"method"}:
                raise ValueError("invalid request")
            method = body.get("method", "both")
            if method not in METHODS:
                raise ValueError("unknown method")
        except (ValueError, UnicodeError):
            self.json(400, {"error": "실험 조건을 확인해 주세요."})
            return
        try:
            prediction = self.server.read_example(method)
        except (OSError, RuntimeError, ValueError, ImportError) as error:
            self.log_error("Inference failed: %s", error)
            self.json(503, {"error": "추론 엔진 또는 모델을 읽지 못했습니다. 서버 로그를 확인해 주세요."})
            return
        self.json(200, prediction)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=3000)
    args = parser.parse_args()
    with ResearchServer((args.host, args.port)) as server:
        print(f"http://{args.host}:{server.server_port}/demo/columns/", flush=True)
        server.serve_forever()
