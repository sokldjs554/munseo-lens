"""Small from-scratch ViT comparator using the same split, geometry head and optimizer."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
import torch
from torch import nn

from doclab.model import N_GEOMETRY, ROOT, ROLES, LayoutPredictor
from train import BATCH, SEED, STEPS, examples, fit, metrics


class LineViT(nn.Module):
    def __init__(self):
        super().__init__()
        # 24x96 crops -> 3x6 tokens. These rectangular patches follow the line aspect ratio.
        self.patches = nn.Conv2d(1, 24, kernel_size=(8, 16), stride=(8, 16))
        self.position = nn.Parameter(torch.zeros(1, 18, 24))
        nn.init.normal_(self.position, std=0.02)
        self.encoder = nn.TransformerEncoderLayer(
            d_model=24, nhead=3, dim_feedforward=48, dropout=0.0, batch_first=True,
            activation="gelu"
        )
        self.geometry = nn.Sequential(nn.Linear(N_GEOMETRY, 24), nn.ReLU())
        self.head = nn.Sequential(nn.Linear(48, 48), nn.ReLU(), nn.Linear(48, len(ROLES)))

    def forward(self, crops, geometry):
        tokens = self.patches(crops).flatten(2).transpose(1, 2) + self.position
        visual = self.encoder(tokens).mean(dim=1)
        return self.head(torch.cat((visual, self.geometry(geometry)), dim=1))


def inspect(model, val, test):
    def predict(data):
        x = torch.from_numpy(data.crops)
        g = torch.from_numpy(data.geometry)
        return torch.cat([model(a, b) for a, b in zip(x.split(BATCH), g.split(BATCH))]).argmax(1).numpy()

    with torch.inference_mode():
        val_result = metrics(val.labels, predict(val))
        test_result = metrics(test.labels, predict(test))
        batches = [(torch.from_numpy(test.crops[j:j+8]), torch.from_numpy(test.geometry[j:j+8]))
                   for j in range(0, len(test.labels) - 7, 8)]
        for j in range(30):
            model(*batches[j % len(batches)])
        milliseconds = []
        for j in range(240):
            inputs = batches[j % len(batches)]
            start = perf_counter()
            model(*inputs)
            milliseconds.append((perf_counter() - start) * 1000)
    return {"parameters": sum(p.numel() for p in model.parameters()),
            "val_macro_f1": val_result["macro_f1"], "test": test_result,
            "p50_ms": float(np.median(milliseconds)), "p95_ms": float(np.percentile(milliseconds, 95))}


def main():
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    records = json.loads((ROOT / "data/manifest.json").read_text())
    val = examples([d for d in records if d["split"] == "val"])
    train = examples([d for d in records if d["split"] == "train"], jitter=True)
    with TemporaryDirectory() as temp:
        state = Path(temp) / "vit.pt"
        history = fit(train, val, STEPS, "vit", factory=LineViT, weight_path=state)
        vit = LineViT().eval()
        vit.load_state_dict(torch.load(state, weights_only=True))
    test = examples([d for d in records if d["split"] == "test"])
    result = {"seed": SEED, "steps": STEPS, "batch_size_train": BATCH, "batch_size_benchmark": 8,
              "runtime": "PyTorch CPU, 1 thread; 30 warmup + 240 timed calls; forward only",
              "vit_fit": history, "vit": inspect(vit, val, test),
              "cnn": inspect(LayoutPredictor("improved").model, val, test)}
    (ROOT / "experiments/model_vit.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({key: result[key] for key in ("vit", "cnn")}))


if __name__ == "__main__":
    main()
