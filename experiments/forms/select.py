"""Select a single resampling scale on validation OCR CER only."""
from collections import Counter
import json
from pathlib import Path
import sys
from time import perf_counter

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from doclab.forms import SCALES, SELECTION, scaled_regions
from doclab.metrics import edit_distance, transcript


def main():
    docs = [d for d in json.loads((ROOT / "data/manifest.json").read_text()) if d["split"] == "val"]
    variants = []
    for scale in SCALES:
        rows = []
        for page in docs:
            ref = transcript(page["regions"])
            with Image.open(ROOT / page["image"]) as image:
                start = perf_counter()
                lines = scaled_regions(image,scale)
                ms = (perf_counter()-start)*1000
            rows.append({"id":page["id"], "characters":len(ref), "edits":edit_distance(ref,transcript(lines)), "ocr_ms":ms})
        cer = sum(r["edits"] for r in rows)/sum(r["characters"] for r in rows)
        print(scale,cer,flush=True)
        variants.append({"scale":scale,"cer":cer,"documents":rows})
    choice = min(variants,key=lambda r:(r["cer"],r["scale"]))
    protocol = {"split":"val","rule":"Minimum corpus CER, then smaller scale; same selected scale for all incoming forms. Lanczos resize, axis-aligned inverse mapping. No test-set scale selection.","selected_scale":choice["scale"],"candidates":variants}
    SELECTION.write_text(json.dumps(protocol,indent=2)+"\n")


if __name__ == "__main__":
    main()
