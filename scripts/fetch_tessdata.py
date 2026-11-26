"""Reproduce the vendored Korean Tesseract language asset and upstream license."""
import hashlib
import tempfile
from pathlib import Path
from urllib.request import urlopen

REV = '87416418657359cb625c412a48b6e1d6d41c29bd'
BASE = f'https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/{REV}/'
FILES = {
    'eng.traineddata': '7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2',
    'kor.traineddata': '6b85e11d9bbf07863b97b3523b1b112844c43e713df8b66418a081fd1060b3b2',
    'LICENSE': 'cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30',
}


def main():
    destination = Path(__file__).resolve().parents[1] / 'assets' / 'tessdata'
    destination.mkdir(parents=True, exist_ok=True)
    for name, digest in FILES.items():
        path = destination / name
        if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
            print(f'Verified {name}')
            continue
        with urlopen(BASE + name, timeout=30) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f'Checksum mismatch for {name}.')
        with tempfile.NamedTemporaryFile(dir=destination, delete=False) as out:
            out.write(data)
        Path(out.name).replace(path)
        print(f'Restored {name}')


if __name__ == '__main__':
    main()
