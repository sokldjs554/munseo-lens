"""Trainable visual encoder and geometry fusion head."""
import torch
from torch import nn

N_GEOMETRY=10
ROLES=("title","field","item","total")


class LineRoleNet(nn.Module):
    def __init__(self):
        super().__init__()
        self.visual = nn.Sequential(
            nn.Conv2d(1, 12, 3, stride=2, padding=1), nn.ReLU(),
            nn.Conv2d(12, 20, 3, stride=2, padding=1), nn.ReLU(),
            nn.Conv2d(20, 24, 3, stride=2, padding=1), nn.ReLU(),
            nn.AvgPool2d((3, 3)), nn.Flatten(),
        )
        self.geometry = nn.Sequential(nn.Linear(N_GEOMETRY, 24), nn.ReLU())
        self.head = nn.Sequential(nn.Linear(24 * 4 + 24, 48), nn.ReLU(), nn.Linear(48, len(ROLES)))

    def forward(self, crops, geometry):
        return self.head(torch.cat((self.visual(crops), self.geometry(geometry)), dim=1))
