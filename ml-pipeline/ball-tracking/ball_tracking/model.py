"""A small CNN regressor: predicts the ball's center position from one frame.

Deliberately not the YOLO-class detector docs/architecture.md Section 8
describes as the production target — that needs a dataset orders of
magnitude larger than the ~1,000 frames available right now (see
docs/phases.md's >=500-labeled-*clips* Phase 0 threshold; this dataset is a
few dozen clips). This model exists to prove the training pipeline (data
loading, a real held-out split, a training loop, an honest accuracy number)
works end to end — see README.md's Results section for what it actually
achieves, and don't mistake it for a production detector.
"""

from __future__ import annotations

import torch
from torch import nn

# 1280x720 downscaled by 8x, preserving the source's exact aspect ratio.
INPUT_WIDTH = 160
INPUT_HEIGHT = 90


class BallCenterNet(nn.Module):
    """Outputs a single (x, y) ball-center prediction, normalized to [0, 1]."""

    def __init__(self) -> None:
        super().__init__()
        self.features = nn.Sequential(
            nn.Conv2d(3, 16, kernel_size=3, padding=1),
            nn.ReLU(),
            nn.MaxPool2d(2),
            nn.Conv2d(16, 32, kernel_size=3, padding=1),
            nn.ReLU(),
            nn.MaxPool2d(2),
            nn.Conv2d(32, 64, kernel_size=3, padding=1),
            nn.ReLU(),
            nn.AdaptiveAvgPool2d(1),
        )
        self.head = nn.Linear(64, 2)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        features = self.features(x).flatten(1)
        return torch.sigmoid(self.head(features))
