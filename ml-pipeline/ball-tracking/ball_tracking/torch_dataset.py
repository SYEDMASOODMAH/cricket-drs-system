"""torch.utils.data.Dataset wrapper around dataset.BallSample."""

from __future__ import annotations

import cv2
import numpy as np
import torch
from torch.utils.data import Dataset

from ball_tracking.dataset import BallSample
from ball_tracking.model import INPUT_HEIGHT, INPUT_WIDTH


class BallImageDataset(Dataset):
    def __init__(self, samples: list[BallSample]) -> None:
        self.samples = samples

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(self, index: int) -> tuple[torch.Tensor, torch.Tensor]:
        sample = self.samples[index]
        image = cv2.imread(str(sample.image_path))
        if image is None:
            raise OSError(f"failed to read {sample.image_path}")
        source_height, source_width = image.shape[:2]
        resized = cv2.resize(image, (INPUT_WIDTH, INPUT_HEIGHT))
        resized = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
        image_tensor = torch.from_numpy(np.ascontiguousarray(resized)).permute(2, 0, 1).float() / 255.0

        target = torch.tensor(
            [sample.center_x / source_width, sample.center_y / source_height],
            dtype=torch.float32,
        )
        return image_tensor, target
