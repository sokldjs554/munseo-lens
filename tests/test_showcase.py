import hashlib
import json
import unittest
from collections import Counter
from datetime import date

from PIL import Image

from scripts.build_showcase import ROOT, SOURCE, SPECS


class ShowcaseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.docs = json.loads((ROOT / "demo/showcase.json").read_text())["documents"]

    def test_separate_sources_and_expected_values(self):
        corpus = json.loads((ROOT / "data/manifest.json").read_text())
        existing_ids = {d["id"] for d in corpus}
        specs = {s["id"]: s for s in SPECS}
        self.assertEqual(Counter(d["family"] for d in self.docs), {"receipt": 2, "invoice": 2})
        self.assertEqual({d["id"] for d in self.docs}, set(specs))
        for d in self.docs:
            spec = specs[d["id"]]
            self.assertNotIn(d["id"], existing_ids)
            self.assertEqual(d["source"], SOURCE)
            expected = sum(qty * unit for _, qty, unit in spec["items"])
            self.assertEqual(d["fields"], {"issuer": spec["issuer"], "date": spec["date"], "amount": str(expected)})
            self.assertEqual(date.fromisoformat(d["fields"]["date"]).isoformat(), spec["date"])

    def test_image_evidence_coordinates_and_ids(self):
        for d in self.docs:
            with self.subTest(doc=d["id"]):
                path = ROOT / "demo" / d["image"]
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), d["sha256"])
                with Image.open(path) as im:
                    self.assertEqual(im.size, (d["width"], d["height"]))
                self.assertEqual(set(d["runs"]), {"baseline", "improved", "int8"})
                for v, run in d["runs"].items():
                    self.assertEqual(run["variant"], v)
                    self.assertEqual((run["width"], run["height"]), (d["width"], d["height"]))
                    self.assertGreater(len(run["regions"]), 0)
                    for region in run["regions"]:
                        x1, y1, x2, y2 = region["box"]
                        self.assertTrue(0 <= x1 < x2 <= d["width"] and 0 <= y1 < y2 <= d["height"])
                        self.assertTrue(region["text"].strip())
                        self.assertIn(region["role"], {"title", "item", "field", "total"})
                    for field, evidence in run["evidence"].items():
                        if run["fields"][field] is None:
                            self.assertIsNone(evidence)
                        else:
                            self.assertTrue(0 <= evidence < len(run["regions"]))


if __name__ == "__main__":
    unittest.main()
