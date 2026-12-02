"""Guard cohort grouping, printed evidence and reproducible sealed inputs."""
import itertools
import re
import unittest
from collections import Counter, defaultdict

from experiments.selective import dataset as ds


class SelectiveCorpus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.test_pages = ds.read_json(ds.CORPUS / "test.json")
        cls.blind_pages = ds.read_json(ds.CORPUS / "blind.json")

    def test_grouping_and_null_design(self):
        docs = defaultdict(list)
        for row in self.test_pages:
            docs[row["document"]].append(row)
        self.assertEqual(len(docs), 32)
        for pages in docs.values():
            self.assertEqual({p["quality"] for p in pages}, {"clean", "photocopy"})
            self.assertEqual(len(pages), 2)
            for key in ("fields", "regions", "null_reasons", "columns", "family"):
                self.assertEqual(pages[0][key], pages[1][key])
        clean = [p for p in self.test_pages if p["quality"] == "clean"]
        self.assertEqual(Counter(p["family"] for p in clean), {f: 8 for f in ds.MAIN})
        self.assertEqual({p["columns"] for p in clean}, {1, 2})
        missing = [p for p in clean if p["fields"]["amount"] is None]
        self.assertEqual(Counter(p["family"] for p in missing), {f: 2 for f in ds.MAIN})
        self.assertEqual(sorted(Counter(p["null_reasons"]["amount"] for p in missing).values()), [4, 4])
        self.assertEqual(len(self.blind_pages), 1)
        self.assertTrue(all(v == 0 for v in ds.overlap(ds.identifiers(self.blind_pages), ds.identifiers(clean)).values()))

    def test_boxes_and_printed_normalized_values(self):
        for row in self.test_pages + self.blind_pages:
            width, height = row["width"], row["height"]
            for region in row["regions"]:
                x, y, right, bottom = region["box"]
                self.assertTrue(0 <= x < right <= width and 0 <= y < bottom <= height)
            for a, b in itertools.combinations((r["box"] for r in row["regions"]), 2):
                self.assertTrue(min(a[2], b[2]) <= max(a[0], b[0]) or min(a[3], b[3]) <= max(a[1], b[1]))
            for key, value in row["fields"].items():
                evidence = [r["text"] for r in row["regions"] if r["field"] == key]
                if value is None:
                    self.assertFalse(evidence)
                    self.assertTrue(row["null_reasons"].get(key))
                    continue
                self.assertEqual(len(evidence), 1)
                printed = evidence[0].replace(",", "")
                if key == "date":
                    printed = re.sub(r"[./]", "-", printed)
                self.assertTrue(value in printed)

    def test_seal_and_historical_audit(self):
        ds.verify(ds.CORPUS)
        lock = ds.read_json(ds.CORPUS / "input-lock.json")
        rows = {"test": self.test_pages, "blind": self.blind_pages}
        audit = ds.audit(rows, ds.file_hashes(ds.CORPUS, rows))
        self.assertEqual(audit, lock["audit"])
        self.assertGreater(audit["tracked_legacy_raster_files"], 500)
        self.assertTrue(all(v == 0 for counts in audit["overlap_counts"].values() for v in counts.values()))


if __name__ == "__main__":
    unittest.main()
