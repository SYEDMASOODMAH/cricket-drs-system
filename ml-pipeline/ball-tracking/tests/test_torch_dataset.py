from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest
from ball_tracking.dataset import BallSample
from ball_tracking.model import INPUT_HEIGHT, INPUT_WIDTH
from ball_tracking.torch_dataset import BallImageDataset


@pytest.fixture
def real_frame(tmp_path: Path) -> Path:
    path = tmp_path / "frame_00001.jpg"
    cv2.imwrite(str(path), np.zeros((720, 1280, 3), dtype=np.uint8))
    return path


def test_getitem_normalizes_target_to_source_resolution(real_frame: Path) -> None:
    sample = BallSample(
        clip_stem="clip-a", frame_index=1, image_path=real_frame, center_x=640.0, center_y=360.0
    )
    dataset = BallImageDataset([sample])

    image_tensor, target = dataset[0]

    assert image_tensor.shape == (3, INPUT_HEIGHT, INPUT_WIDTH)
    assert target.tolist() == pytest.approx([0.5, 0.5])


def test_getitem_raises_on_unreadable_image(tmp_path: Path) -> None:
    missing = tmp_path / "missing.jpg"
    sample = BallSample(clip_stem="clip-a", frame_index=1, image_path=missing, center_x=0, center_y=0)
    dataset = BallImageDataset([sample])

    with pytest.raises(OSError):
        dataset[0]
