import json
import re
import unittest
from collections import Counter, defaultdict
from itertools import combinations

from PIL import Image

from experiments.columns import data


class ColumnCorpusTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.splits = {s: data.load_split(s) for s in data.FAMILIES}
        cls.lock = json.loads((data.CORPUS / "input-lock.json").read_text())

    def test_locked_inputs_and_prior_overlap(self):
        lock = self.lock
        self.assertEqual(lock["generation"]["generator_sha256"], data.digest(data.HERE / "data.py"))
        for split in self.splits:
            self.assertEqual(lock["manifest_sha256"][split], data.digest(data.CORPUS / f"{split}.json"))
        ids = {s: data.identities(rows, data.CORPUS) for s, rows in self.splits.items()}
        for name, manifest, base in [
            ("legacy", data.ROOT / "data/manifest.json", data.ROOT),
            ("discovery_suite", data.ROOT / "experiments/unseen_forms/manifest.json", data.ROOT / "experiments/unseen_forms"),
        ]:
            self.assertEqual(data.digest(manifest), lock["legacy_manifest_sha256"][name])
            ids[name] = data.identities(json.loads(manifest.read_text()), base)
        for a, b in combinations(ids, 2):
            if a in self.splits or b in self.splits:
                stored = lock["overlap_counts"].get(f"{a}/{b}", lock["overlap_counts"].get(f"{b}/{a}"))
                self.assertEqual(stored, dict.fromkeys(ids[a], 0))
                for key in ids[a]:
                    self.assertFalse(ids[a][key] & ids[b][key], (a, b, key))

    def test_transactions_views_and_rendered_evidence(self):
        for split, pages in self.splits.items():
            groups = defaultdict(list)
            for page in pages:
                groups[page["document"]].append(page)
                path = data.CORPUS / page["image"]
                self.assertEqual(data.digest(path), self.lock["image_sha256"][page["image"]])
                self.assertEqual(page["split"], split)
                self.assertEqual(page["columns"], data.COLUMNS[page["family"]])
                with self.subTest(doc=page["id"]), Image.open(path) as image:
                    self.assertEqual(image.size, (page["width"], page["height"]))
                    labels = Counter(r["field"] for r in page["regions"] if r["field"])
                    self.assertEqual(labels, {"issuer": 1, "date": 1, "amount": 1})
                    line_amounts = []
                    for region in page["regions"]:
                        x, y, right, bottom = region["box"]
                        self.assertTrue(0 <= x < right <= image.width and 0 <= y < bottom <= image.height)
                        self.assertLess(image.crop(region["box"]).convert("L").getextrema()[0], 160)
                        printed = region["text"]
                        field = region["field"]
                        if field:
                            normalized = printed.replace(",", "").replace("/", "-").replace(".", "-")
                            self.assertIn(page["fields"][field], normalized)
                        charge = re.search(r"([0-9,]+)원$", printed)
                        if region["role"] == "item" and charge:
                            value = int(charge[1].replace(",", ""))
                            line_amounts.append(-value if "할인" in printed else value)
                    self.assertEqual(sum(line_amounts), int(page["fields"]["amount"]))
            self.assertEqual(set(data.FAMILIES[split]), {p["family"] for p in pages})
            for views in groups.values():
                self.assertCountEqual([p["quality"] for p in views], data.QUALITIES)
                self.assertEqual(views[0]["fields"], views[1]["fields"])
                self.assertEqual(views[0]["regions"], views[1]["regions"])

    def test_holdout_family_support(self):
        clean = [p for p in self.splits["test"] if p["quality"] == "clean"]
        self.assertEqual({p["columns"] for p in clean}, {1, 2})
        counts = Counter(p["family"] for p in clean)
        self.assertGreaterEqual(len(counts), 3)
        self.assertGreaterEqual(min(counts.values()), 6)


if __name__ == "__main__":
    unittest.main()
