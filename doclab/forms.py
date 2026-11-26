"""Recognize a Korean single-column form using a validation-selected OCR scale."""
import argparse
import json
import math
from pathlib import Path

from PIL import Image

from doclab.model import LayoutPredictor, ROOT
from doclab.pipeline import MAX_PIXELS, _prepare_image, iter_pages, ocr_regions, run_pipeline

SCALES = (1.0, 1.5, 2.0, 3.0)
SELECTION = ROOT / "experiments/forms/selection.json"


def scaled_regions(source, scale):
    original = _prepare_image(source)
    if scale not in SCALES:
        raise ValueError("Unsupported OCR scale.")
    # Keep the OCR input within the runtime image limit even for large PDF pages.
    factor = min(scale, math.sqrt(MAX_PIXELS / (original.width * original.height)))
    size = tuple(max(1, math.floor(value * factor)) for value in original.size)
    if size == original.size:
        return ocr_regions(original)
    view = original.resize(size, Image.Resampling.LANCZOS)
    regions = ocr_regions(view)
    for region in regions:
        x1, y1, x2, y2 = region["box"]
        region["box"] = [math.floor(x1 * original.width / view.width),
                         math.floor(y1 * original.height / view.height),
                         min(original.width, math.ceil(x2 * original.width / view.width)),
                         min(original.height, math.ceil(y2 * original.height / view.height))]
    return regions


class FormsReader:
    def __init__(self, scale=None, learned=True):
        self.scale = 1.0 if scale is None else scale
        self.layout = LayoutPredictor("onnx")
        self.kie = None
        if learned:
            from doclab.learned_kie import LearnedKIE
            self.kie = LearnedKIE()

    def predict(self, source, *, lines=None):
        image = _prepare_image(source)
        if lines is None:
            lines = scaled_regions(image, self.scale)
        result = run_pipeline(image, "onnx", predictor=self.layout, regions=lines)
        result["variant"] = "forms_v2"
        result["ocr_scale_requested"] = self.scale
        result["field_method"] = "v1_rules"
        if self.kie is not None:
            result = backfill_fields(result, self.kie)
        return result


def learned_fields(result, kie):
    ranked = kie.extract(result["regions"], result["width"], result["height"])
    values, evidence = ranked["fields"], ranked["evidence"]
    warnings = []
    if not result["regions"]:
        warnings.append("no_text_detected")
    indices = {}
    for key, value in values.items():
        item = evidence.get(key)
        index = item["region"] if item is not None else None
        indices[key] = index
        if value is None:
            warnings.append("missing_" + key)
        elif result["regions"][index]["confidence"] < .70:
            warnings.append("low_confidence_" + key)
    return {**result, "fields":values, "evidence":indices, "span_evidence":evidence,
            "warnings":warnings, "field_method":"learned_kie"}


def backfill_fields(result, kie):
    """Recover missing values, keeping explicit rule conflicts as review cases."""
    neural = learned_fields(result, kie)
    fields, indices = result["fields"].copy(), result["evidence"].copy()
    spans = {}
    warnings = list(result["warnings"])
    methods = {key:"rule" if value is not None else "none" for key,value in fields.items()}
    for key,value in fields.items():
        recovered = neural["fields"][key]
        if value is not None or recovered is None or "ambiguous_"+key in warnings:
            continue
        fields[key], indices[key] = recovered, neural["evidence"][key]
        methods[key], spans[key] = "neural", neural["span_evidence"][key]
        warnings = [w for w in warnings if w != "missing_"+key]
        if "low_confidence_"+key in neural["warnings"]:
            warnings.append("low_confidence_"+key)
    return {**result, "fields":fields, "evidence":indices, "span_evidence":spans,
            "warnings":warnings, "field_method":"rules_then_learned", "field_sources":methods}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--rules", action="store_true", help="Use the v1 field rules with the new OCR.")
    parser.add_argument("--experimental-scale", action="store_true", help="Use validation-selected Lanczos scaling.")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    scale = json.loads(SELECTION.read_text())["selected_scale"] if args.experimental_scale else 1.0
    reader = FormsReader(scale=scale, learned=not args.rules)
    pages = [dict(page=i, **reader.predict(image)) for i,image in enumerate(iter_pages(args.input),1)]
    value = json.dumps({"pages":pages}, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(value, encoding="utf8")
    else:
        print(value, end="")


if __name__ == "__main__":
    main()
