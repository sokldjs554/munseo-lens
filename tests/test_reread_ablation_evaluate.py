"""Scoring fixtures with absent gold, changed wrong strings and paired timings."""
import copy
import csv
import io
import unittest

from experiments.reread_ablation import evaluate as ev


class RereadScorer(unittest.TestCase):
    def setUp(self):
        self.arms = ev.ARMS["confirmatory"]
        self.refs = [{"id": quality, "family": "f", "document": "doc", "quality": quality,
                      "fields": dict(zip(ev.FIELDS, ("issuer", "date", None)))} for quality in ("a", "b")]
        self.hashes = {"a": "a", "b": "b"}
        self.rows = []
        for repeat, ref, position, arm in ev.schedule(self.refs, self.arms):
            values = {"native_only": (None, "x", "y"), "selective": ("issuer", "z", None),
                      "revised": ("bad", None, None)}[arm]
            row = {k: ref[k] for k in ev.historical.IDENTITY}
            out = {"fields": dict(zip(ev.FIELDS, values)),
                   "evidence": {f: 0 if v is not None else None for f, v in zip(ev.FIELDS, values)},
                   "regions": [{"text": "read", "box": [1, 1, 2, 2]}],
                   "audit": {"reread": arm != "native_only", "crop_ocr_calls": 2 if arm != "native_only" else 0,
                             "reason": "gate", "fields": {f: {"reason": "fixture"} for f in ev.FIELDS}}}
            self.rows.append(dict(row, repeat=repeat, arm=arm, position=position, prediction=out,
                                  elapsed_ns=(repeat + self.arms.index(arm))*1000000, image_sha256=ref["id"]))

    def test_paired_counts_nulls_two_views_latency_and_evidence(self):
        outputs, times = ev.observations(self.refs, self.hashes, self.arms, self.rows)
        summary = ev.aggregate(self.refs, outputs, times, self.arms)
        tallies = summary["groups"]["overall"]["selective"]
        self.assertEqual((tallies["slots"], tallies["timed_runs"], tallies["exact"], tallies["wrong"],
                          tallies["held"], tallies["appropriate_null"], tallies["withheld_answerable"]), (6, 4, 2, 2, 2, 2, 0))
        pair = summary["paired"]["overall"]["native_only_to_selective"]
        self.assertEqual((pair["gained_exact"], pair["different_wrong"], pair["filled_to_hold"], pair["removed_wrong"]), (2, 2, 2, 2))
        self.assertEqual((pair["median_paired_ms"], pair["transitions"]["amount"]["wrong"]["appropriate_null"]), (1, 2))
        reg = summary["paired"]["overall"]["selective_to_revised"]
        self.assertEqual((reg["introduced_wrong"], reg["lost_exact"], reg["filled_to_hold"]), (2, 2, 2))
        self.assertEqual(summary["all_views"]["revised"]["fully_answerable_transactions"], 0)
        self.assertIsNone(summary["bootstrap"]["percentile_95"]["selective_to_revised"]["all_three_rate"]["interval"])
        csv_rows = list(csv.DictReader(io.StringIO(ev.ledger(self.refs, outputs, self.arms).decode("utf-8-sig"))))
        self.assertEqual(len(csv_rows), 6)
        self.assertEqual(csv_rows[0]["selective_evidence_xyxy"], "[1, 1, 2, 2]")

    def test_schedule_and_determinism_fail_closed(self):
        def invalid(rows):
            with self.assertRaises(ValueError):
                ev.observations(self.refs, self.hashes, self.arms, rows)
        invalid(self.rows[:-1])
        invalid(self.rows[::-1])
        for field, value in (("image_sha256", "changed"), ("elapsed_ns", 0)):
            rows = copy.deepcopy(self.rows)
            rows[0][field] = value
            invalid(rows)
        rows = copy.deepcopy(self.rows)
        rows[-1]["prediction"]["audit"]["reason"] = "unstable"
        invalid(rows)
        rows = copy.deepcopy(self.rows)
        rows[0]["prediction"]["audit"].update(reread=True, crop_ocr_calls=2)
        invalid(rows)

    def test_transaction_requires_all_six_exact(self):
        outputs, times = ev.observations(self.refs, self.hashes, self.arms, self.rows)
        for ref in self.refs:
            ref["fields"]["amount"] = "10"
            for arm in self.arms:
                outputs[ref["id"], arm]["fields"] = dict(ref["fields"])
        outputs["a", "revised"]["fields"]["amount"] = "20"
        result = ev.aggregate(self.refs, outputs, times, self.arms)
        self.assertEqual(result["all_views"]["native_only"]["both_views_all_three"], 1)
        self.assertEqual(result["all_views"]["revised"]["both_views_all_three"], 0)
        self.assertEqual(result["groups"]["overall"]["revised"]["fully_answered_correct"], 1)
