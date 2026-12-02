"""Compare the public baseline and always-on readers to all archived v3 page outputs."""
import hashlib
import json
from pathlib import Path

from PIL import Image

from experiments.columns.capture import RUNS, environment, inputs
from experiments.selective.policy import Reader

HERE = Path(__file__).resolve().parent
ARMS = {"baseline": "baseline", "always": "columns"}
ARCHIVES = {
    "discovery": "407f72d480bf9c6593c2edaebf4ca592b752dd3c5638f524e0999da8dc4687d0",
    "test": "aa7db0f834478c6aea07f55f3a67ba6f515d708056efae4578e940c9fad1ec43",
    "regression": "ab93ea0319a64d9c2f6d012bb5fc22ec766473b45178d78107ea9ca8c665aaf2",
}


def check():
    readers = {name: Reader(name) for name in ARMS}
    result = {
        "archive_revision": "512ef31",
        "scope": "Fresh per-arm page OCR and inference. Compare every published output key and value after removing the additional audit envelope.",
        "policy_sha256": hashlib.sha256((HERE / "policy.py").read_bytes()).hexdigest(),
        "runtime": environment(),
        "sets": {},
    }
    for dataset, checksum in ARCHIVES.items():
        archive = (RUNS / (dataset + ".json")).read_bytes()
        if hashlib.sha256(archive).hexdigest() != checksum:
            raise ValueError(f"Changed v3 archive: {dataset}")
        frozen = {r["id"]: r for r in json.loads(archive)}
        files = inputs(dataset)
        if len(files) != len(frozen) or {i for i, _, _ in files} != set(frozen):
            raise ValueError(f"Archive and image coverage differ: {dataset}")
        mismatches = {name: {} for name in ARMS}
        for doc_id, path, image_hash in files:
            if image_hash != frozen[doc_id]["image_sha256"]:
                raise ValueError(f"Changed v3 raster: {doc_id}")
            for name, old in ARMS.items():
                with Image.open(path) as image:
                    actual = readers[name].predict(image)
                del actual["audit"]
                expected = frozen[doc_id]["outputs"][old]
                if actual != expected:
                    mismatches[name][doc_id] = sorted(
                        key for key in actual.keys() | expected.keys()
                        if key not in actual or key not in expected or actual[key] != expected[key]
                    )
        result["sets"][dataset] = {
            "archive_sha256": checksum, "pages": len(files),
            "exact_pages": {n: len(files) - len(diff) for n, diff in mismatches.items()},
            "mismatched_output_keys_by_page": mismatches,
        }
        print(dataset, result["sets"][dataset]["exact_pages"], flush=True)
    return result


if __name__ == "__main__":
    report = check()
    (HERE / "legacy-check.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf8"
    )
    if any(d for s in report["sets"].values() for d in s["mismatched_output_keys_by_page"].values()):
        raise SystemExit("Legacy comparator parity failed")
