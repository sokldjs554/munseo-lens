"""The gate sees page pixels and OCR only. All raster fixtures predate this policy."""
from importlib import import_module
from unittest.mock import patch

from PIL import Image
import pytest

from doclab.model import ROOT
from experiments.columns.infer import ColumnReader


def policy():
    return import_module('experiments.selective.policy')


def lines(*strings):
    return [dict(text=text, confidence=.95, box=[10, 20 + 40*i, 210, 44 + 40*i])
            for i, text in enumerate(strings)]


def run(native, regional=(), *, blocks=True):
    module = policy()
    image = Image.new('RGB', (600, 480), 'white')
    bounds = [((0, 0, 260, 340), (310, 0, 600, 340))] if blocks else []
    reader = module.Reader('selective')
    # Replace the OCR/geometry boundaries while running the actual layout, KIE and policy.
    with patch.object(module, 'scaled_regions', return_value=native) as full, \
         patch.object(module, 'column_blocks', return_value=bounds), \
         patch.object(module, '_tesseract', side_effect=list(regional)) as crops:
        result = reader.predict(image)
    assert full.call_count == 1
    assert crops.call_count == result['audit']['crop_ocr_calls']
    assert result['audit']['reread'] == bool(crops.call_count)
    return result


def test_supported_native_values_skip_even_with_gutter():
    native = lines('발행처 솔나무', '발행일 2025/08/12', '소계 12,000원', '최종 결제금액 10,000원')
    result = run(native)
    assert result['fields'] == {'issuer': '솔나무', 'date': '2025-08-12', 'amount': '10000'}
    assert not result['audit']['reread']


def test_subtotal_refund_discount_counterparty_and_due_date_abstain():
    native = lines('공급받는자 상호명 미루상사', '납품 예정일 2025-09-01',
                   '소계 8,000원', '할인합계 2,000원', '환불 결제금액 6,000원')
    result = run(native, blocks=False)
    assert result['fields'] == dict.fromkeys(('amount', 'date', 'issuer'))
    assert not result['audit']['reread']
    assert all(v['reason'] for v in result['audit']['fields'].values())


def test_crop_metadata_recovery_preserves_supported_native_total_and_evidence():
    native = lines('결제금액 10,000원')
    regional = [lines('공급자 솔나무', '할인 합계 6,000원'), lines('거래일 2025.08.12')]
    result = run(native, regional)
    assert result['audit']['reread']
    assert result['fields'] == {'issuer': '솔나무', 'date': '2025-08-12', 'amount': '10000'}
    for key, expected in [('issuer', '공급자 솔나무'), ('date', '거래일 2025.08.12'), ('amount', '결제금액 10,000원')]:
        row = result['regions'][result['evidence'][key]]
        assert row['text'] == expected
        assert row['box'] in [c['box'] for c in result['audit']['fields'][key]['candidates']]
    assert result['regions'][result['evidence']['date']]['box'][0] == 320


def test_competing_final_amounts_across_readings_abstain_with_both_sources():
    result = run(lines('합계 11,000원'), [lines('합계 10,000원'), lines('작성일 2025.03.07')])
    assert result['fields']['amount'] is result['evidence']['amount'] is None
    trace = result['audit']['fields']['amount']
    assert 'conflict' in trace['reason']
    assert {c['value'] for c in trace['candidates']} == {'11000', '10000'}


def test_missing_crop_text_counts_as_attempt_and_preserves_native_conflict():
    result = run(lines('합계 11,000원', '최종 결제금액 10,000원'), [[], []])
    assert result['audit']['crop_ocr_calls'] == 2
    assert result['fields']['amount'] is None
    assert 'ambiguous_amount' in result['warnings']


def test_heading_uses_first_value_in_its_own_column():
    native = [dict(text=text, box=box, confidence=.95) for text, box in [
        ('대여 업체', [30, 100, 145, 127]), ('이용 업체', [320, 100, 460, 127]),
        ('누리공방', [30, 144, 152, 170]), ('두빛상사', [320, 143, 470, 170])]]
    result = run(native, blocks=False)
    assert result['fields']['issuer'] == '누리공방'
    assert result['audit']['fields']['issuer']['candidates'][0]['label_box'] == native[0]['box']


@pytest.mark.parametrize('new,old', [('baseline', 'baseline'), ('always', 'columns')])
def test_comparators_reproduce_v3(new, old):
    with Image.open(ROOT / 'experiments/unseen_forms/images/new-settlement-01-clean.png') as image:
        expected = ColumnReader(old).predict(image)
        actual = policy().Reader(new).predict(image)
    audit = actual.pop('audit')
    assert actual == expected
    assert audit['reread'] == (new == 'always')


def test_independent_successful_crop_can_veto_even_with_empty_second_crop():
    result = run(lines('합계 10,000원'), [lines('합계 12,000원'), []])
    assert result['fields']['amount'] is None
    assert {c['value'] for c in result['audit']['fields']['amount']['candidates']} == {'10000', '12000'}


@pytest.mark.parametrize('text', ['합계 1000 2000원', '결제금액 12,000원 14,000원'])
def test_separate_amount_tokens_veto_even_another_clear_total(text):
    result = run(lines('합계 10,000원', text), blocks=False)
    assert result['fields']['amount'] is None
    assert 'conflict' in result['audit']['fields']['amount']['reason']


def test_heading_cannot_consume_following_label_as_a_name():
    result = run(lines('공급자', '발행처 솔나무'), blocks=False)
    assert result['fields']['issuer'] == '솔나무'


@pytest.mark.parametrize('native', [
    ('환불', '합계 20,000원'),
    ('합계 20,000원', '쿠폰 할인 2,000원'),
    ('공급받는자', '상호명 가람상사'),
])
def test_section_and_adjustment_context_prevent_false_positives(native):
    result = run(lines(*native), blocks=False)
    assert not any(result['fields'].values())


def test_gross_total_cannot_override_final_card_payment_after_discount():
    result = run(lines('합계 18,000원', '할인 2,000원', '카드 결제액 16,000원'), blocks=False)
    assert result['fields']['amount'] in (None, '16000')


def test_raw_readings_disagree_even_when_second_value_has_only_weak_support():
    from doclab.forms import FormsReader
    predict = FormsReader.predict

    def read(self, page, *, lines):
        result = predict(self, page, lines=lines)
        if any(r['text'] == '할인 6,000원' for r in lines):
            index = next(i for i,r in enumerate(lines) if r['text'] == '할인 6,000원')
            result['fields']['amount'] = '6000'
            result['evidence']['amount'] = index
            result['field_sources']['amount'] = 'neural'
        return result

    with patch.object(FormsReader, 'predict', read):
        result = run(lines('합계 10,000원'), [lines('할인 6,000원'), lines('접수일 2025-03-01')])
    assert result['fields']['amount'] is None
    assert 'conflict' in result['audit']['fields']['amount']['reason']
    assert result['audit']['fields']['amount']['columns_proposal']['value'] == '6000'


def test_malformed_adjustment_amount_does_not_crash():
    result = run(lines('합계 17000원', '할인 ,원'), blocks=False)
    assert set(result['fields']) == {'amount', 'issuer', 'date'}
