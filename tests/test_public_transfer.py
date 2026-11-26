import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


def load(path):
    return json.loads((ROOT / path).read_text())


class PublicTransferTest(unittest.TestCase):
    def test_displayed_predictions_match_frozen_verdicts_and_source_boxes(self):
        public = load('demo/transfer/examples.json')['examples']
        marked = load('experiments/transfer/evidence_references.json')
        native = load('experiments/transfer/results.json')['rows']
        browser = load('experiments/transfer/browser_results.json')['rows']
        self.assertEqual([example['id'] for example in public], [row['id'] for row in marked])
        for example, annotation in zip(public, marked, strict=True):
            name = annotation['filename']
            expected = dict(next(row for row in native if row['filename'] == name))
            expected['browser_photo'] = next(row['browser_photo'] for row in browser if row['filename'] == name)
            for field, result in example['fields'].items():
                self.assertIn(field, ('date', 'amount'))
                for key, prediction in result['predictions'].items():
                    status = expected[key][field]['status']
                    self.assertEqual(result[key], status)
                    value = prediction['value']
                    self.assertEqual(value is None, status == 'abstained')
                    self.assertEqual(value == str(result['reference']), status == 'exact')
                    if value is not None and field == 'amount':
                        self.assertEqual(value, str(result['reference']))
                    line = prediction['evidence_box_original']
                    self.assertEqual(line is None, value is None)
                    if line:
                        inside = [
                            line[0] <= (x0+x1)/2 < line[2] and line[1] <= (y0+y1)/2 < line[3]
                            for x0, y0, x1, y1 in annotation['boxes'][field]]
                        self.assertEqual(prediction['evidence_covers_reference'], any(inside))
                        self.assertEqual(prediction['evidence_covers_displayed'], inside[0])
        example = public[0]['fields']['date']
        self.assertEqual(example['reference'], '2025-10-05')
        self.assertEqual(example['predictions']['v2']['value'], '2026-10-05')
        self.assertTrue(example['predictions']['v2']['evidence_covers_displayed'])
