"""Loopback HTTP service for single-image OCR, layout and field extraction."""
import argparse
import io
import json
import socket
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

from PIL import Image, UnidentifiedImageError

from doclab.pipeline import VARIANTS, _check_size, run_pipeline

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
IMAGE_FORMATS = {'image/png': 'PNG', 'image/jpeg': 'JPEG', 'image/webp': 'WEBP'}
LOOPBACK_NAMES = {'localhost', '127.0.0.1', '::1'}


@lru_cache(maxsize=len(VARIANTS))
def load_predictor(variant):
    from doclab.model import LayoutPredictor
    return LayoutPredictor(variant='int8' if variant == 'receipt' else variant)


def is_local_origin(origin):
    if origin in (None, 'null'):
        return True
    try:
        parsed = urlsplit(origin)
        return parsed.scheme in ('http', 'https') and parsed.hostname in LOOPBACK_NAMES
    except ValueError:
        return False


class Handler(BaseHTTPRequestHandler):
    server_version = 'MunseoLens/1'
    timeout = 20

    def reply(self, status, body):
        raw = json.dumps(body, ensure_ascii=False, allow_nan=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(raw)))
        self.send_header('Cache-Control', 'no-store')
        origin = self.headers.get('Origin')
        if origin and is_local_origin(origin):
            self.send_header('Access-Control-Allow-Origin', origin)
            self.send_header('Vary', 'Origin')
            self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
            self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if urlsplit(self.path).path == '/health':
            self.reply(200, {'status': 'ok', 'variants': VARIANTS})
        else:
            self.reply(404, {'error': 'Unknown route. Use POST /predict or GET /health.'})

    def do_OPTIONS(self):
        if not is_local_origin(self.headers.get('Origin')):
            self.reply(403, {'error': 'Use a local viewer origin.'})
        elif urlsplit(self.path).path == '/predict':
            self.reply(200, {})
        else:
            self.reply(404, {'error': 'Unknown route.'})

    def do_POST(self):
        target = urlsplit(self.path)
        if target.path != '/predict':
            return self.reply(404, {'error': 'Unknown route.'})
        if not is_local_origin(self.headers.get('Origin')):
            return self.reply(403, {'error': 'Use a local viewer origin.'})
        variant = parse_qs(target.query, keep_blank_values=True).get('variant', ['improved'])[0]
        if variant not in VARIANTS:
            return self.reply(400, {'error': 'Unknown variant.', 'variants': VARIANTS})
        mime = self.headers.get_content_type()
        if mime not in IMAGE_FORMATS:
            return self.reply(415, {'error': 'Send raw image/png, image/jpeg or image/webp bytes.'})
        if self.headers.get('Content-Length') is None:
            return self.reply(411, {'error': 'Content-Length is required.'})
        try:
            size = int(self.headers['Content-Length'])
        except ValueError:
            return self.reply(400, {'error': 'Invalid Content-Length.'})
        if size > MAX_UPLOAD_BYTES:
            return self.reply(413, {'error': 'Maximum upload size is 8 MiB.'})
        if size <= 0:
            return self.reply(400, {'error': 'Empty or invalid image payload.'})
        try:
            raw = self.rfile.read(size)
            if len(raw) != size:
                return self.reply(400, {'error': 'Incomplete image payload.'})
            with Image.open(io.BytesIO(raw)) as image:
                # Smartphone JPEGs may contain an auxiliary depth/HDR frame.
                primary_mpo = variant == 'receipt' and mime == 'image/jpeg' and image.format == 'MPO'
                if image.format != IMAGE_FORMATS[mime] and not primary_mpo:
                    return self.reply(415, {'error': 'Content-Type does not match image format.'})
                try:
                    _check_size(*image.size)
                except ValueError as exc:
                    return self.reply(413, {'error': str(exc)})
                decoded = image.copy()
        except Image.DecompressionBombError:
            return self.reply(413, {'error': 'Decoded image exceeds the supported pixel limit.'})
        except (UnidentifiedImageError, OSError, ValueError):
            return self.reply(400, {'error': 'Could not decode image payload.'})
        try:
            with decoded:
                result = run_pipeline(decoded, variant, load_predictor(variant))
        except Exception as exc:
            self.log_error('Inference failed: %s', exc)
            return self.reply(503, {'error': 'Inference engine failed. See the local server log.'})
        self.reply(200, result)


class LocalServer(HTTPServer):
    allow_reuse_address = True


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args(argv)
    try:
        with LocalServer(('127.0.0.1', args.port), Handler) as server:
            print(f'Munseo Lens listening at http://127.0.0.1:{server.server_port}', flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        return
    except socket.error as exc:
        parser.exit(1, f'Server error: {exc}\n')


if __name__ == '__main__':
    main()
