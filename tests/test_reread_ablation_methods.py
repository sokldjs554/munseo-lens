"""Only old rasters and hand-written line cases may be used to select methods."""
from unittest.mock import patch

from PIL import Image
import pytest

from doclab import forms
from doclab.model import ROOT
from experiments.reread_ablation.methods import make_reader
from experiments.selective import policy


OLD = ROOT / 'experiments/selective/corpus/images'


def read(reader, page):
    with Image.open(OLD / f'sel-{page}.png') as image:
        return reader.predict(image)


@pytest.mark.parametrize('page,gold,held', [
    ('ferry_freight-01-photocopy', '초롱별연안운송', True),
    ('ferry_freight-08-photocopy', '자작길연안운송', True),
    ('ferry_freight-06-clean', '아침뜰연안운송', False),
    ('ferry_freight-08-clean', '자작길연안운송', False),
])
def test_copy_markers_and_genuine_values_in_old_ocr(page, gold, held):
    revised = read(make_reader('revised'), page)
    original = read(make_reader('selective'), page)
    before = original['audit']['fields']['issuer']
    after = revised['audit']['fields']['issuer']
    assert before['reason'] == ('supported_columns' if held else 'held_conflicting_labelled_values')
    assert before['value'] == ('보관용' if held else None)
    marker, *others = after['candidates']
    assert marker == {**before['candidates'][0], 'rejected': 'document_copy_marker'}
    assert (marker['source'], marker['text']) == ('columns', '운송사 보관용')
    assert marker['box'] == marker['label_box']
    assert revised['audit']['crop_ocr_calls'] == original['audit']['crop_ocr_calls'] == 2
    for field in ('amount', 'date'):
        assert revised['audit']['fields'][field] == original['audit']['fields'][field]
    if held:
        assert (after['reason'], after['value'], revised['evidence']['issuer']) == (
            'held_document_copy_marker', None, None)
        assert not others
    else:
        assert (after['reason'], after['value']) == ('supported_columns', gold)
        assert others == before['candidates'][1:]
        evidence = revised['regions'][revised['evidence']['issuer']]
        assert evidence['text'] == '운송사 ' + gold and evidence['box'] == others[0]['box']


def test_native_only_matches_frozen_policy_with_just_the_actuator_disabled():
    page = 'ferry_freight-04-clean'
    with patch.object(policy, '_regional', side_effect=lambda image, native, blocks, **kw: (native, 0)) as gate:
        reference = read(policy.Reader('selective'), page)
    assert gate.call_count == 1
    reader = make_reader('native_only')
    with patch('doclab.forms.ocr_regions', wraps=forms.ocr_regions) as full:
        actual = read(reader, page)
    assert full.call_count == 1
    assert actual == reference
    assert actual['audit']['crop_ocr_calls'] == 0 and not actual['audit']['reread']
    assert actual['audit']['blocks'] and actual['audit']['reread_eligible_fields']
    assert actual['audit']['fields']['issuer']['columns_proposal'] is None
    assert read(make_reader('selective'), page)['fields']['issuer'] == '은모래연안운송'


@pytest.mark.parametrize('value,expected', [
    ('보 관 용', None), ('제출용', None), ('보관용기상사', '보관용기상사'),
    ('제출용지공업', '제출용지공업'), ('서용', '서용'),
])
def test_copy_marker_requires_complete_value_and_preserves_evidence(value, expected):
    reader = make_reader('revised')
    lines = [dict(text=f'발행처 {value}', confidence=.94, box=[2, 3, 130, 24])]
    with patch.dict(reader.predict.__globals__, scaled_regions=lambda image, scale: lines,
                    column_blocks=lambda image: []):
        result = reader.predict(Image.new('RGB', (200, 100), 'white'))
    trace = result['audit']['fields']['issuer']
    assert result['fields']['issuer'] == expected
    assert trace['candidates'][0]['text'] == lines[0]['text']
    assert trace['candidates'][0]['source'] == 'native'
    assert trace['reason'] == ('held_document_copy_marker' if expected is None else 'supported_native')


def test_distinct_genuine_issuer_candidates_still_conflict_after_marker_rejection():
    rows = [dict(text='운송사 ' + text, confidence=.91, box=[20, y, 160, y + 20])
            for y, text in [(25, '보관용'), (55, '두빛공방'), (85, '서솔공방')]]
    reader = make_reader('revised')
    with patch.dict(reader.predict.__globals__, scaled_regions=lambda image, scale: rows,
                    column_blocks=lambda image: []):
        result = reader.predict(Image.new('RGB', (200, 130), 'white'))
    assert result['fields']['issuer'] is result['evidence']['issuer'] is None
    assert result['audit']['fields']['issuer']['reason'] == 'held_conflicting_labelled_values'


def test_unknown_arm_is_an_error():
    with pytest.raises(ValueError):
        make_reader('unknown')
