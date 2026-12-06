"""Residual scorer for monetary evidence candidates."""

from torch import nn


class AmountReviewHead(nn.Module):
    """Add one learned correction per row to the frozen candidate scores."""

    def __init__(self, feature_dim):
        super().__init__()
        self.correction = nn.Linear(feature_dim, 1)
        nn.init.zeros_(self.correction.weight)
        nn.init.zeros_(self.correction.bias)

    def forward(self, features, base_scores):
        if features.ndim != 2 or features.shape[1] != self.correction.in_features:
            raise ValueError("features must have shape [N, feature_dim]")
        if base_scores.shape != (features.shape[0],):
            raise ValueError("base_scores must have shape [N]")
        return base_scores + self.correction(features).squeeze(-1)
