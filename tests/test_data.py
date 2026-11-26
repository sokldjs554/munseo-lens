import hashlib
import json
import re
import unittest
from collections import Counter, defaultdict
from datetime import date

from PIL import Image

from doclab.data import DEFAULT_FONT, FAMILIES, QUALITIES, ROOT, examples, render


class SyntheticDatasetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = json.loads((ROOT / "data/manifest.json").read_text(encoding="utf-8"))

    def test_split_integrity_and_coverage(self):
        self.assertEqual(Counter(r["split"] for r in self.records), {"train": 180, "val": 24, "test": 48})
        ids, images, contents = set(), set(), set()
        templates = defaultdict(set)
        cells = Counter()
        for r in self.records:
            self.assertNotIn(r["id"], ids)
            ids.add(r["id"])
            digest = hashlib.sha256((ROOT / r["image"]).read_bytes()).hexdigest()
            self.assertNotIn(digest, images)
            images.add(digest)
            content = tuple(r["fields"][key] for key in ("issuer", "date", "amount"))
            self.assertNotIn(content, contents)
            contents.add(content)
            templates[r["split"]].add(r["template"])
            cells[r["split"], r["family"], r["quality"]] += 1
        self.assertEqual(len(set.union(*templates.values())), sum(map(len, templates.values())))
        for family in FAMILIES:
            for quality in QUALITIES:
                self.assertEqual(cells["train", family, quality], 45 if quality == "clean" else 9)
                self.assertEqual(cells["val", family, quality], 2)
                self.assertEqual(cells["test", family, quality], 4)

    def test_regions_values_and_page_sizes(self):
        for r in self.records:
            with self.subTest(doc_id=r["id"]), Image.open(ROOT / r["image"]) as image:
                self.assertEqual(image.size, (r["width"], r["height"]))
                keys = Counter(line["field"] for line in r["regions"] if line["field"])
                self.assertEqual(keys, {"issuer": 1, "date": 1, "amount": 1})
                self.assertEqual(date.fromisoformat(r["fields"]["date"]).isoformat(), r["fields"]["date"])
                total = 0
                for line in r["regions"]:
                    x1, y1, x2, y2 = line["box"]
                    self.assertTrue(0 <= x1 < x2 <= image.width and 0 <= y1 < y2 <= image.height)
                    self.assertLess(image.crop(line["box"]).getextrema()[0], 180)
                    self.assertIn(line["role"], ("title", "field", "item", "total"))
                    if line["field"]:
                        self.assertEqual(line["value"], r["fields"][line["field"]])
                    if line["role"] == "item":
                        total += int(re.search(r"([0-9,]+)원$", line["text"])[1].replace(",", ""))
                self.assertEqual(str(total), r["fields"]["amount"])

    @unittest.skipUnless(DEFAULT_FONT.exists(), "Install fonts-noto-cjk to exercise the renderer")
    def test_deterministic_content(self):
        for args in list(examples())[::29]:
            image, record = render(*args)
            second_image, second_record = render(*args)
            self.assertEqual(record, second_record)
            self.assertEqual(image.tobytes(), second_image.tobytes())


if __name__ == "__main__":
    unittest.main()
