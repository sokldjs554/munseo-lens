import io
import json
import threading
from http.client import HTTPConnection

from PIL import Image

from doclab.model import ROOT
from doclab.service import Handler, LocalServer


def test_camera_jpeg_and_recovery_on_the_same_onnx_server():
    # Camera MPO files carry a primary JPEG plus auxiliary frames, e.g. depth/HDR.
    original = ROOT / 'demo/live/cases/normal-form.png'
    with Image.open(original) as image:
        primary = image.convert('RGB')
    auxiliary = Image.new('RGB', primary.size, 'white')
    body = io.BytesIO()
    primary.save(body, format='MPO', save_all=True, append_images=[auxiliary], quality=95)
    camera_jpeg = body.getvalue()
    with Image.open(io.BytesIO(camera_jpeg)) as image:
        assert image.format == 'MPO' and image.n_frames == 2

    with LocalServer(('127.0.0.1', 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()

        def predict(data, mime):
            client = HTTPConnection('127.0.0.1', server.server_port, timeout=15)
            try:
                client.request('POST', '/predict?variant=onnx', data, {'Content-Type': mime})
                response = client.getresponse()
                return response.status, json.loads(response.read())
            finally:
                client.close()

        try:
            assert predict(camera_jpeg, 'image/png')[0] == 415
            assert predict(b'corrupt', 'image/jpeg')[0] == 400
            status, result = predict(camera_jpeg, 'image/jpeg')
            assert status == 200
            assert result['fields'] == {'issuer': '모래서점', 'date': '2024-04-30', 'amount': '53600'}
            assert result['fields']['amount'] in result['regions'][result['evidence']['amount']]['text'].replace(',', '')
            blank = io.BytesIO()
            auxiliary.save(blank, format='PNG')
            status, empty = predict(blank.getvalue(), 'image/png')
            assert status == 200
            assert empty['fields'] == empty['evidence'] == dict.fromkeys(result['fields'])
            assert empty['regions'] == [] and 'no_text_detected' in empty['warnings']
        finally:
            server.shutdown()
            worker.join(timeout=3)
