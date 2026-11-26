import unittest

import numpy as np
from PIL import Image

from doclab.model import LayoutPredictor, ROOT, WEIGHTS, line_inputs


class ModelTest(unittest.TestCase):
    def test_clipping_and_input_order(self):
        image = Image.new("L", (100, 50), "white")
        a, b = [-2, 3, 24, 9], [30, 21, 72, 34]
        crops, geometry = line_inputs(image, [a, b])
        _, reverse = line_inputs(image, [b, a])
        self.assertEqual(crops.shape, (2, 1, 24, 96))
        self.assertEqual(geometry[0, 0], 0)
        np.testing.assert_equal(geometry, reverse[::-1])
        with self.assertRaises(ValueError):
            line_inputs(image, [[101, 0, 110, 10]])

    def test_inference_and_export_agreement(self):
        import json
        doc = next(d for d in json.loads((ROOT / "data/manifest.json").read_text()) if d["split"] == "val")
        with Image.open(ROOT / doc["image"]) as image:
            boxes = [r["box"] for r in doc["regions"]]
            inputs = line_inputs(image, boxes)
            for variant in WEIGHTS:
                predictor = LayoutPredictor(variant)
                self.assertEqual(predictor.predict(image, []), [])
                self.assertEqual(len(predictor.predict(image, boxes)), len(boxes))
            native = LayoutPredictor("improved").logits(*inputs)
            exported = LayoutPredictor("onnx").logits(*inputs)
            np.testing.assert_allclose(native, exported, atol=1e-4, rtol=1e-4)
