"""CPU inference for semantic roles of OCR line boxes (coordinates in source pixels)."""
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
ROLES = ("title", "field", "item", "total")
CROP_SIZE = (96, 24)
N_GEOMETRY = 10
WEIGHTS = {
    "baseline": "baseline.pt",
    "improved": "improved.pt",
    "onnx": "layout.onnx",
    "int8": "layout.int8.onnx",
}


def line_inputs(image, boxes):
    """Make one tensor row per box, preserving caller order including tied heights."""
    width, height = image.size
    gray = image.convert("L")
    images = np.empty((len(boxes), 1, CROP_SIZE[1], CROP_SIZE[0]), dtype=np.float32)
    geometry = np.empty((len(boxes), N_GEOMETRY), dtype=np.float32)
    clipped = []
    for box in boxes:
        x1, y1, x2, y2 = (int(round(v)) for v in box)
        x1, y1 = max(0, x1), max(0, y1)
        x2, y2 = min(width, x2), min(height, y2)
        if x1 >= x2 or y1 >= y2:
            raise ValueError(f"Box has no area inside image: {box}")
        clipped.append((x1, y1, x2, y2))

    centers = np.asarray([(y1 + y2) / 2 for _, y1, _, y2 in clipped])
    for i, (x1, y1, x2, y2) in enumerate(clipped):
        crop = gray.crop((x1, y1, x2, y2)).resize(CROP_SIZE, Image.Resampling.BILINEAR)
        images[i, 0] = 1.0 - np.asarray(crop, dtype=np.float32) / 255.0
        # Treat centers within half the line height as belonging to the same row.
        delta = centers - centers[i]
        above, below = -delta[delta < -(y2 - y1) / 2], delta[delta > (y2 - y1) / 2]
        geometry[i] = (
            x1 / width, y1 / height, x2 / width, y2 / height,
            (x2 - x1) / width, 8 * (y2 - y1) / height,
            len(above) / max(1, len(boxes) - 1), len(below) / max(1, len(boxes) - 1),
            min(1, 4 * min(above) / height) if len(above) else 1.0,
            min(1, 4 * min(below) / height) if len(below) else 1.0,
        )
    return images, geometry


class LayoutPredictor:
    def __init__(self, variant="improved", model_dir=None):
        if variant not in WEIGHTS:
            raise ValueError(f"Unknown model variant {variant!r}")
        self.variant = variant
        path = Path(model_dir or ROOT / "models") / WEIGHTS[variant]
        if variant in ("onnx", "int8"):
            import onnxruntime as ort

            options = ort.SessionOptions()
            options.intra_op_num_threads = 1
            options.inter_op_num_threads = 1
            self.session = ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])
        else:
            import torch
            from .torch_layout import LineRoleNet

            self.model = LineRoleNet()
            self.model.load_state_dict(torch.load(path, map_location="cpu", weights_only=True))
            self.model.eval()

    def logits(self, crops, geometry):
        if self.variant in ("onnx", "int8"):
            return self.session.run(["logits"], {"crops": crops, "geometry": geometry})[0]
        import torch

        with torch.inference_mode():
            return self.model(torch.from_numpy(crops), torch.from_numpy(geometry)).numpy()

    def predict(self, image: Image.Image, boxes: list[list[int]]) -> list[str]:
        if not len(boxes):
            return []
        predictions = self.logits(*line_inputs(image, boxes)).argmax(axis=1)
        return [ROLES[index] for index in predictions]
