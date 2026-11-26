"""Compare the same eight source pages under one controlled degradation at a time."""
import json
from collections import Counter
from pathlib import Path
import sys

from PIL import Image
import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from doclab.data import QUALITIES, render
from doclab.metrics import counts, summarize
from doclab.model import LayoutPredictor
from doclab.pipeline import ocr_regions, run_pipeline


def main():
    torch.set_num_threads(1)
    manifest = json.loads((ROOT / "data/manifest.json").read_text())
    pages = [d for d in manifest if d["split"] == "test" and d["quality"] == "clean"]
    models = {v: LayoutPredictor(v) for v in ("baseline", "improved", "int8")}
    samples = []
    aggregates = {q: {v: Counter() for v in models} for q in QUALITIES}
    for page in pages:
        index = int(page["id"].rsplit("-", 1)[1])
        layout = int(page["template"].rsplit("-", 1)[1])
        for quality in QUALITIES:
            image, truth = render("test", page["family"], index, layout, quality)
            if truth["fields"] != page["fields"]:
                raise ValueError("Paired source text differs")
            if [r["text"] for r in truth["regions"]] != [r["text"] for r in page["regions"]]:
                raise ValueError("Paired region transcription differs")
            if quality == "clean":
                with Image.open(ROOT / page["image"]) as saved:
                    if image.tobytes() != saved.tobytes():
                        raise ValueError("Renderer differs from the published clean image")
            lines = ocr_regions(image)
            predictions = {}
            for variant, model in models.items():
                result = run_pipeline(image, variant, predictor=model, regions=lines)
                c = counts(truth, result)
                aggregates[quality][variant].update(c)
                predictions[variant] = {
                    "fields": result["fields"], "evidence": result["evidence"],
                    "warnings": result["warnings"], "counts": dict(c),
                }
            samples.append({"source": page["id"], "quality": quality, "expected_fields": truth["fields"],
                            "ocr": lines, "runs": predictions})
    totals = {q:{v:summarize(c) for v,c in models_.items()} for q,models_ in aggregates.items()}
    out = Path(__file__).parent
    for filename, value in [("summary",totals),("samples",samples)]:
        (out / f"{filename}.json").write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n")
    for q, v in totals.items():
        print(q, [round(v["improved"][key], 3) for key in ("cer","layout_f1","kie_em")])


if __name__ == "__main__":
    main()
