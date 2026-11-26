"""Assemble pinned local OCR and ONNX browser assets without npm installation."""
import argparse
import gzip
import hashlib
import io
import json
import tarfile
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
LIVE = ROOT / 'demo' / 'live'
PACKAGES = {
    'tesseract.js': ('6.0.1', '4a208f2560a527ea9fc339ba2fdf125c13bca6638c194a149379601a1418d0ed', {
        'dist/tesseract.min.js': 'vendor/tesseract.min.js', 'dist/worker.min.js': 'vendor/worker.min.js',
        'LICENSE.md': 'licenses/tesseract-js.txt', 'dist/tesseract.min.js.LICENSE.txt': 'vendor/tesseract.min.js.LICENSE.txt',
        'dist/worker.min.js.LICENSE.txt': 'vendor/worker.min.js.LICENSE.txt'}),
    'tesseract.js-core': ('6.0.0', '197b53b6bc42b7270c99b079e438992096d71a2b9b8237c6349491bd22fbd5a0', {
        'tesseract-core-simd-lstm.wasm.js': 'vendor/tesseract-core-simd-lstm.wasm.js', 'LICENSE': 'licenses/tesseract-core.txt'}),
    'onnxruntime-web': ('1.17.3', '030e82b5f637a4246d83597a011822353b7f7db683958c27c12f9d33643879bd', {
        'dist/ort.wasm.min.js': 'vendor/ort.wasm.min.js', 'dist/ort-wasm-simd.wasm': 'vendor/ort-wasm-simd.wasm.gz'}),
}
NOTICES = {
    'LICENSE': ('onnxruntime.txt', '2f07c72751aed99790b8a4869cf2311df85a860b22ded05fa22803587a48922c'),
    'ThirdPartyNotices.txt': ('onnxruntime-third-party.txt', '4f9e2bb7b4b407d710a68168615bbc6f70e3d7cc8ba9410fb6c65d92fa71accf'),
}


def check(data, expected, label):
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f'Checksum mismatch for {label}')
    return data


def build(cache=None):
    vendor = LIVE / 'vendor'
    vendor.mkdir(parents=True, exist_ok=True)
    for name, (version, checksum, files) in PACKAGES.items():
        archive = f'{name}-{version}.tgz'
        path = cache / archive if cache else None
        if path and path.is_file():
            binary = path.read_bytes()
        else:
            with urlopen(f'https://registry.npmjs.org/{name}/-/{archive}', timeout=90) as response:
                binary = response.read()
            if path:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(check(binary, checksum, name))
        with tarfile.open(fileobj=io.BytesIO(check(binary, checksum, name))) as bundle:
            for source, target in files.items():
                data = bundle.extractfile('package/' + source).read()
                if target.endswith('.gz'):
                    data = gzip.compress(data, mtime=0)
                (LIVE / target).write_bytes(data)
    for name, (local, expected) in NOTICES.items():
        path = LIVE / 'licenses' / local
        if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == expected:
            continue
        with urlopen(f'https://cdn.jsdelivr.net/gh/microsoft/onnxruntime@v1.17.3/{name}', timeout=30) as resource:
            path.write_bytes(check(resource.read(), expected, name))
    language = check((ROOT / 'assets/tessdata/kor.traineddata').read_bytes(),
                     '6b85e11d9bbf07863b97b3523b1b112844c43e713df8b66418a081fd1060b3b2', 'Korean language model')
    (vendor / 'kor.traineddata.gz').write_bytes(gzip.compress(language, mtime=0))
    english = check((ROOT / 'assets/tessdata/eng.traineddata').read_bytes(),
                    '7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2', 'English language model')
    (vendor / 'eng.traineddata.gz').write_bytes(gzip.compress(english, mtime=0))
    (LIVE / 'licenses/tessdata.txt').write_bytes((ROOT / 'assets/tessdata/LICENSE').read_bytes())
    (vendor / 'layout.onnx').write_bytes((ROOT / 'models/layout.onnx').read_bytes())
    manifest = {p.name: {'bytes': p.stat().st_size, 'sha256': hashlib.sha256(p.read_bytes()).hexdigest()}
                for p in sorted(vendor.iterdir()) if p.is_file()}
    (LIVE / 'assets.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(f'Prepared {len(manifest)} files, {sum(f["bytes"] for f in manifest.values()):,} bytes.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path)
    build(parser.parse_args().cache)
