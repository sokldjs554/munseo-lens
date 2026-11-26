import hashlib
import json

import numpy as np
import torch

from doclab.learned_kie import FIELDS, ROOT, LearnedKIE, candidates, features


def test_number_normalization_and_evidence_spans():
    regions = [{"text": "거래일자 ２０２４년 ２월 ２９일 １３:４５"}, {"text": "합계 ７３,０００ 원"},
               {"text": "잘못된 날짜 2023.02.29"}]
    options = candidates(regions)
    assert [c.value for c in options if c.field == "date"] == ["2024-02-29"]
    amount = next(c for c in options if c.field == "amount" and c.row == 1)
    assert amount.value == "73000"
    import unicodedata
    line = unicodedata.normalize("NFKC", regions[1]["text"])
    assert line[amount.start:amount.end] == "73,000 원"


def test_frozen_ranker_inputs_and_export_parity():
    from train_learned_kie import Ranker
    freeze = json.loads((ROOT / "experiments/learned_kie/freeze.json").read_text())
    assert len(set(freeze["train_document_ids"])) == 180
    assert len(set(freeze["validation_document_ids"])) == 24
    assert not set(freeze["train_document_ids"]) & set(freeze["validation_document_ids"])
    for name, expected in freeze["weights_and_config_sha256"].items():
        assert hashlib.sha256((ROOT / "models" / name).read_bytes()).hexdigest() == expected

    runner = LearnedKIE()
    assert runner.extract([], 100, 100) == {"fields":dict.fromkeys(FIELDS), "evidence":dict.fromkeys(FIELDS)}
    rows = [{"text":"합계 73,000원", "role":"total", "box":[10, 88, 75, 98], "confidence":.98},
            {"text":"발행일 2024-02-29", "role":"field", "box":[10, 20, 75, 30], "confidence":.99}]
    x = features(rows,100,100,candidates(rows))
    model = Ranker().eval()
    model.load_state_dict(torch.load(ROOT / "models/kie_ranker.pt", map_location="cpu", weights_only=True))
    with torch.inference_mode():
        logits = model(torch.from_numpy(x)).numpy()
    exported = runner.session.run(["logits"], {"features":x})[0]
    np.testing.assert_allclose(logits, exported, rtol=1e-5, atol=1e-5)
    result = runner.extract(rows,100,100)
    assert result["fields"]["date"] == "2024-02-29"
    assert result["evidence"]["date"]["region"] == 1
