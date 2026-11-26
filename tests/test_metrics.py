from doclab.metrics import counts, edit_distance, matches, summarize, transcript


def region(text="한", role="title", box=(0,0,10,10)):
    return dict(text=text, role=role, box=box)


def test_duplicates_wrong_roles_and_empty_outputs():
    truth = dict(regions=[region()], fields=dict(issuer="가", date="2024-02-29", amount="100"))
    duplicate = dict(regions=[region(),region()], fields={})
    assert matches(truth["regions"],duplicate["regions"]) == 1
    assert summarize(counts(truth,duplicate))["layout_f1"] == 2/3
    miss = summarize(counts(truth,dict(regions=[],fields={})))
    assert (miss["cer"],miss["layout_f1"],miss["kie_em"]) == (1,0,0)
    assert counts(truth,dict(regions=[region(role="item")],fields={}))["tp"] == 0


def test_boundary_and_unicode():
    assert matches([region()], [region(box=(0,0,5,10))]) == 1
    assert matches([region()], [region(box=(0,0,4,10))]) == 0
    assert edit_distance("한글", "한굴!") == 2
    assert transcript([region("한 글")]) == "한글"


def test_plausible_wrong_date_is_scored_as_a_miss():
    from doclab.pipeline import extract_fields
    src = region("발행일 2024-03-06", "field")
    fields, evidence, warnings = extract_fields([{**src, "confidence": .99}])
    assert fields["date"] == "2024-03-06" and evidence["date"] == 0
    gt = {"regions":[region("발행일 2024-03-05", "field")],
          "fields":dict(issuer="가",date="2024-03-05",amount="1500")}
    assert counts(gt, {"regions":[src],"fields":fields})["date"] == 0
