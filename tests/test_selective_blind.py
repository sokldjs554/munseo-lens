import hashlib
import json

from PIL import Image
import pytest


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def exercise(tmp_path, monkeypatch):
    from experiments.selective import blind

    corpus = tmp_path / "corpus"
    page = corpus / "blind/exercise.png"
    page.parent.mkdir(parents=True)
    Image.new("RGB", (10, 8), "#89abcd").save(page)
    # Labels are deliberately absent until a test explicitly releases them.
    reference = encoded([{"image": "blind/exercise.png",
                          "fields": {"issuer": "ACME", "date": None, "amount": "700"},
                          "regions": [{"text": "7.00", "box": [0, 1, 5, 3], "field": "amount"}],
                          "null_reasons": {"date": "No date line"}}])
    seal = {"image_sha256": {"blind/exercise.png": sha(page.read_bytes())},
            "manifest_sha256": {"blind.json": sha(reference)}}
    (corpus / "input-lock.json").write_bytes(encoded(seal))
    monkeypatch.setattr(blind, "CORPUS", corpus)
    session = tmp_path / "private"

    def run(stage):
        return blind.main([stage, "--session", str(session)])

    return run, corpus, session, reference


def complete_sheet(session):
    path = session / "worksheet.json"
    sheet = json.loads(path.read_bytes())
    for key, value in {"issuer": "ACME", "date": None, "amount": "701"}.items():
        row = sheet["fields"][key]
        row.update(expected_value=value, expected_hold=value is None, reason="My reading")
    sheet["fields"]["issuer"]["evidence"]["line"] = "ACME"
    sheet["fields"]["date"]["evidence"]["absence"] = "Date line absent"
    sheet["fields"]["amount"]["evidence"]["box"] = [0, 1, 5, 3]
    path.write_bytes(encoded(sheet))
    return sheet


def test_prepare_and_lock_need_no_labels_and_preserve_work(exercise):
    run, corpus, session, _ = exercise
    assert run("prepare") == 0
    assert (session / "document.png").read_bytes() == (corpus / "blind/exercise.png").read_bytes()
    assert session.stat().st_mode & 0o077 == 0
    for row in json.loads((session / "worksheet.json").read_bytes())["fields"].values():
        assert row["expected_value"] is row["expected_hold"] is row["reason"] is None
        assert all(value is None for value in row["evidence"].values())
    assert run("lock") != 0
    assert run("compare") != 0
    assert not (session / "locked.json").exists()
    assert not (session / "comparison.json").exists()
    sheet = complete_sheet(session)
    run("prepare")
    assert json.loads((session / "worksheet.json").read_bytes()) == sheet
    assert run("lock") == 0
    locked = (session / "locked.json").read_bytes()
    assert run("lock") == 0
    assert (session / "locked.json").read_bytes() == locked


@pytest.mark.parametrize("patch", [
    {"expected_hold": "false"}, {"expected_hold": True}, {"reason": " "},
    {"evidence": {"box": [0, 0, 11, 8]}}, {"evidence": {"absence": "Missing"}},
])
def test_cannot_lock_incomplete_or_contradictory_judgment(exercise, patch):
    run, _, session, _ = exercise
    assert run("prepare") == 0
    sheet = complete_sheet(session)
    sheet["fields"]["issuer"].update(patch)
    (session / "worksheet.json").write_bytes(encoded(sheet))
    assert run("lock") != 0
    assert not (session / "locked.json").exists()


def test_comparison_retries_and_keeps_full_evidence_for_same_pixels(exercise, monkeypatch):
    from experiments.selective import blind
    run, corpus, session, reference = exercise
    assert run("prepare") == 0
    complete_sheet(session)
    assert run("lock") == 0
    (corpus / "blind.json").write_bytes(reference)
    calls = []

    def predict(method, image):
        assert image.size == (10, 8) and image.getpixel((0, 0)) == (137, 171, 205)
        image.putpixel((0, 0), (0, 0, 0))
        calls.append(method)
        if calls == ["baseline", "always"]:
            raise RuntimeError("fixture interrupted")
        return {"fields": {"issuer": "ACME", "date": None, "amount": "700"},
                "regions": [{"text": "ACME", "box": [0, 0, 1, 1]},
                            {"text": "7.00", "box": [0, 1, 5, 3]}],
                "evidence": {"issuer": 0, "date": None, "amount": 1},
                "audit": {"reread": method != "baseline", "reason": "fixture",
                          "fields": {key: {"reason": "fixture"} for key in ("issuer","date","amount")}},
                "warnings": ["fixture"]}

    monkeypatch.setattr(blind, "predict", predict)
    assert run("compare") != 0
    assert not (session / "comparison.json").exists()
    assert run("compare") == 0
    result = json.loads((session / "comparison.json").read_bytes())
    assert list(result["outputs"]) == ["baseline", "always", "selective"]
    assert result["outputs"]["always"]["warnings"] == ["fixture"]
    assert result["outputs"]["always"]["audit"]["reread"]
    amount = result["comparison"]["amount"]
    assert amount["human"]["expected_value"] == "701" and amount["gold"]["value"] == "700"
    assert amount["gold"]["regions"][0]["text"] == "7.00"
    assert amount["methods"]["always"]["evidence"]["box"] == [0, 1, 5, 3]
    assert not amount["methods"]["always"]["matches_human_value"]
    assert amount["methods"]["always"]["matches_gold_value"]
    assert result["comparison"]["date"]["gold"]["absence_reason"] == "No date line"
    assert run("compare") == 0
    assert calls == ["baseline", "always"] + ["baseline", "always", "selective"] * 2

    def changed(method, image):
        return dict(predict(method, image), warnings=["new evidence"])

    monkeypatch.setattr(blind, "predict", changed)
    assert run("compare") != 0
    mismatch, = session.glob("replay-*.json")
    assert json.loads(mismatch.read_bytes())["outputs"]["always"]["warnings"] == ["new evidence"]
    assert json.loads((session / "comparison.json").read_bytes()) == result
    result["outputs"]["always"]["warnings"].append("edited")
    edited = encoded(result)
    (session / "comparison.json").write_bytes(edited)
    assert run("compare") != 0
    assert (session / "comparison.json").read_bytes() == edited


@pytest.mark.parametrize("target", ["document.png", "worksheet.json", "locked.json", "blind.json"])
def test_changed_inputs_rejected_before_prediction(exercise, monkeypatch, target):
    from experiments.selective import blind
    run, corpus, session, reference = exercise
    assert run("prepare") == 0
    complete_sheet(session)
    assert run("lock") == 0
    (corpus / "blind.json").write_bytes(reference)
    path = (corpus if target == "blind.json" else session) / target
    if target == "locked.json":
        data = json.loads(path.read_bytes())
        data["worksheet"]["fields"]["amount"]["expected_value"] = "702"
        path.chmod(0o600)
        path.write_bytes(encoded(data))
    else:
        path.write_bytes(path.read_bytes() + b" ")
    monkeypatch.setattr(blind, "predict", lambda *a: pytest.fail("changed input reached CPU pass"))
    assert run("compare") != 0
    assert not (session / "comparison.json").exists()
