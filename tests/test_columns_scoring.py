"""Verify paired clustered weighting, factorial signs and the abstention denominator."""
import unittest

from experiments.columns.score import METHODS, field_state, paired, transition_table


def view(doc, scores):
    return {"template": "form", "document": doc, "methods": {
        m: {"correct": n, "states": {"issuer": "held", "date": "wrong", "amount": "exact"}}
        for m, n in zip(METHODS, scores)}}


class FactorialScoring(unittest.TestCase):
    def test_multiple_quality_views_share_a_cluster(self):
        pages = [view("a", [0, 1, 0, 3]), view("a", [1, 1, 1, 2]), view("b", [3, 3, 3, 3])]
        result = paired(pages, resamples=300)
        self.assertAlmostEqual(result["both_minus_baseline"]["delta"], 4 / 9)
        self.assertAlmostEqual(result["interaction"]["delta"], 3 / 9)
        self.assertEqual(result["both_minus_baseline"]["transactions"], {"improved": 1, "tied": 1, "declined": 0})
        self.assertEqual(result["both_minus_baseline"]["ci95"], [0.0, 4 / 6])
        self.assertAlmostEqual(result["columns_minus_data"]["delta"], -1 / 9)

    def test_states_retain_every_field_including_abstentions(self):
        self.assertEqual(field_state("003", None), "held")
        self.assertEqual(field_state("003", "3"), "wrong")
        self.assertEqual(field_state("003", "003"), "exact")
        p = view("a", [1, 1, 1, 1])
        p["methods"]["columns"]["states"]["issuer"] = "wrong"
        result = transition_table([p])["baseline_to_columns"]
        self.assertEqual(result["issuer"]["held"]["wrong"], 1)
        self.assertEqual(result["issuer"]["exact"]["wrong"], 0)
        self.assertEqual(sum(sum(row.values()) for row in result["issuer"].values()), 1)
