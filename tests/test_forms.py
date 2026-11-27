import json
from PIL import Image
import pytest
import doclab.forms as forms
from doclab.model import ROOT


def test_inverse_scaling_retains_source_bounds(monkeypatch):
    image = Image.new("RGB", (101, 137), "white")
    def fake_ocr(view):
        assert view.size == (151,205)
        return [{"box":[1,2,151,205], "text":"x", "confidence":1.0}]
    monkeypatch.setattr(forms, "ocr_regions", fake_ocr)
    assert forms.scaled_regions(image,1.5)[0]["box"] == [0,1,101,137]
    with pytest.raises(ValueError):
        forms.scaled_regions(image,10)


def test_empty_page_yields_traceable_abstentions():
    result = forms.FormsReader().predict(Image.new("RGB",(160,120),"white"))
    assert result["fields"] == {"issuer": None, "date": None, "amount": None}
    assert result["regions"] == []
    assert "no_text_detected" in result["warnings"]


def test_scale_is_selected_only_on_validation_set():
    m=json.loads((ROOT/"data/manifest.json").read_text())
    allowed={d["id"] for d in m if d["split"]=="val"}
    selection=json.loads(forms.SELECTION.read_text())
    for item in selection["candidates"]:
        assert {r["id"] for r in item["documents"]} == allowed
    assert min(selection["candidates"],key=lambda c:(c["cer"],c["scale"]))["scale"] == selection["selected_scale"]


def test_ranker_keeps_conflicting_amounts_empty():
    class Stub:
        def extract(self, regions, width, height):
            return {"fields":{"issuer":None,"date":None,"amount":"9000"},
                    "evidence":{"issuer":None,"date":None,"amount":{"region":0}}}
    result={"width":160,"height":120,"regions":[{"confidence":.95}],
            "fields":{"issuer":None,"date":None,"amount":None},
            "evidence":{"issuer":None,"date":None,"amount":None},
            "warnings":["ambiguous_amount"]}
    recovered=forms.backfill_fields(result,Stub())
    assert recovered["fields"]["amount"] is None
    assert recovered["warnings"] == ["ambiguous_amount"]


@pytest.mark.parametrize("entrypoint", [
    ("doclab.forms",),
    ("doclab.pipeline", "--variant", "onnx"),
])
def test_scanned_pdf_pages_keep_independent_values_and_evidence(tmp_path, entrypoint):
    import subprocess
    import sys

    def source(name):
        with Image.open(ROOT / "demo/live/cases" / (name + ".png")) as image:
            return image.convert("RGB")

    first = source("normal-form")
    pages = [Image.new("RGB", first.size, "white"), source("missing-date"), source("conflicting-amounts")]
    document, report = tmp_path / "scans.pdf", tmp_path / "result.json"
    first.save(document, save_all=True, append_images=pages, resolution=150)
    module, *options = entrypoint
    subprocess.run([sys.executable, "-m", module, str(document), *options, "--output", str(report)],
                   cwd=ROOT, check=True, capture_output=True, timeout=45)
    results = json.loads(report.read_text(encoding="utf-8"))["pages"]
    assert [r["page"] for r in results] == [1, 2, 3, 4]
    filled, blank, no_date, conflict = results
    assert filled["fields"] == {"issuer":"모래서점", "date":"2024-04-30", "amount":"53600"}
    assert blank["fields"] == blank["evidence"] == dict.fromkeys(filled["fields"])
    assert blank["regions"] == [] and "no_text_detected" in blank["warnings"]
    assert no_date["fields"]["date"] is no_date["evidence"]["date"] is None
    assert no_date["fields"]["amount"] == "15000" and "missing_date" in no_date["warnings"]
    assert conflict["fields"]["amount"] is conflict["evidence"]["amount"] is None
    assert conflict["fields"]["date"] == "2025-03-19" and "ambiguous_amount" in conflict["warnings"]
