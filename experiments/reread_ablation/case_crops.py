"""Export the two README evidence excerpts in original pixels, with a margin for context."""
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "experiments/selective/corpus"
EXCERPTS = (
    ("blind/exercise.png", (32, 180, 405, 242), "binding-final.png"),
    ("images/sel-ferry_freight-01-photocopy.png", (32, 120, 405, 252), "ferry-copy.png"),
)


def main():
    output = ROOT / "docs/evidence"
    output.mkdir(exist_ok=True)
    for source, box, filename in EXCERPTS:
        with Image.open(CORPUS / source) as page:
            page.crop(box).save(output / filename)


if __name__ == "__main__":
    main()
