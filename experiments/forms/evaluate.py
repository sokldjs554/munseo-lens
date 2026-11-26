"""Score the locked form OCR and KIE methods on the same 48 synthetic test pages."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys
from time import perf_counter

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from doclab.forms import FormsReader, SELECTION, backfill_fields, learned_fields
from doclab.learned_kie import LearnedKIE
from doclab.metrics import FIELDS, counts, summarize


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def grade(fields, reference):
    return {k: ("exact" if fields[k] == reference[k] else "empty" if fields[k] is None else "wrong") for k in FIELDS}


def main():
    reader = FormsReader(scale=json.loads(SELECTION.read_text())["selected_scale"], learned=False)
    native = FormsReader(learned=False)
    ranker = LearnedKIE()
    docs = [d for d in json.loads((ROOT / "data/manifest.json").read_text()) if d["split"] == "test"]
    former = {d["id"]:d["runs"]["onnx"] for d in json.loads((ROOT / "experiments/predictions.json").read_text())}
    aggregates = defaultdict(lambda:defaultdict(Counter))
    transitions = Counter()
    samples, public = [], {}
    timing, native_timing = [], []
    for page in docs:
        with Image.open(ROOT / page["image"]) as image:
            start = perf_counter()
            scaled = reader.predict(image)
            final = learned_fields(scaled, ranker)
            timing.append((perf_counter() - start) * 1000.)
            start = perf_counter()
            native_out = native.predict(image)
            deployed = backfill_fields(native_out, ranker)
            native_timing.append((perf_counter() - start) * 1000.)
        old = former[page["id"]]
        if native_out["regions"] != old["regions"]:
            raise ValueError("Native OCR no longer matches the v1 baseline.")
        variants = {"native_rules":old, "native_learned":learned_fields(old,ranker),
                    "resized_rules":scaled, "resized_learned":final, "native_hybrid":deployed}
        for name,result in variants.items():
            count = counts(page, result)
            for group in ("overall", "family/"+page["family"], "quality/"+page["quality"]):
                aggregates[group][name].update(count)
        labels = {name: grade(r["fields"],page["fields"]) for name,r in variants.items()}
        for key in FIELDS:
            transitions[labels["native_rules"][key]+"_to_"+labels["native_hybrid"][key]] += 1
        samples.append({"id":page["id"], "quality":page["quality"], "family":page["family"],
                        "fields":page["fields"], "outcomes":labels, "ms":timing[-1],
                        "predicted_fields":{name:r["fields"] for name,r in variants.items()}})
        public[page["id"]] = deployed
    for page in json.loads((ROOT / "demo/showcase.json").read_text())["documents"]:
        with Image.open(ROOT / "demo" / page["image"]) as image:
            public[page["id"]] = backfill_fields(native.predict(image), ranker)
    metrics = {group:{v:summarize(c) for v,c in scores.items()} for group,scores in aggregates.items()}
    output = Path(__file__).parent
    save(output/"metrics.json",metrics)
    save(output/"pairs.json",{"transitions":dict(transitions),"cases":samples,
                              "selected_scale":reader.scale,
                              "latency_scope":"In-process wall clock, image open before timer, OCR+layout+KIE, batch 1, model preloaded, each of 48 held-out PNGs once",
                              "scaled_latency_ms":{"p50":np.percentile(timing,50),"p95":np.percentile(timing,95)},
                              "native_hybrid_latency_ms":{"p50":np.percentile(native_timing,50),"p95":np.percentile(native_timing,95)}})
    save(ROOT/"demo/forms-v2.json",{"metrics":metrics["overall"]["native_hybrid"],"runs":public})
    print({v:(c["cer"],c["layout_f1"],c["kie_em"]) for v,c in metrics["overall"].items()})
    print(transitions)


if __name__ == "__main__":
    main()
