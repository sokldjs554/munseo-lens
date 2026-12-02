"""Bake the saved study's display data from the locked experiment artifacts."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
EXPERIMENT = ROOT / "experiments/columns"
OLD = ROOT / "experiments/unseen_forms"
CASE = "new-settlement-01-clean"


def read(file):
    return json.loads(file.read_text())


def case(file):
    return next(row for row in read(file) if row["id"] == CASE)


def base():
    return {
        "case": case(OLD / "manifest.json"),
        "history": case(OLD / "predictions.json")["outputs"]["current"],
    }


def study_set(name):
    result_path = EXPERIMENT / "results"
    if name != "test":
        result_path /= name
    predictions = {p["id"]: p for p in read(EXPERIMENT / "runs" / f"{name}.json")}
    pages = read(result_path / "pages.json")
    for page in pages:
        for method, verdict in page["methods"].items():
            output = predictions[page["id"]]["outputs"][method]
            verdict["fields"] = output["fields"]
            verdict["lines"] = {
                field: output["regions"][i]["text"] if isinstance(i, int) else None
                for field, i in output["evidence"].items()
            }
    summary = read(result_path / "summary.json")
    return {
        "groups": summary["groups"],
        "paired_by_columns": summary.get("paired_by_columns", {}),
        "pages": pages,
    }


def build():
    data = base()
    data["discovery"] = case(EXPERIMENT / "runs/discovery.json")["outputs"]
    data["test"] = study_set("test")
    data["regression"] = study_set("regression")
    data["timing"] = read(EXPERIMENT / "results/timing.json")["groups"]
    data["testFiles"] = {
        p["id"]: {"image": p["image"], "title": p["regions"][0]["text"]}
        for p in read(EXPERIMENT / "corpus/test.json")
    }
    encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    (HERE / "data.js").write_text("window.COLUMN_STUDY=" + encoded + ";\n")


if __name__ == "__main__":
    build()
