from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest
from ball_tracking.wasb_affine import get_frame_transform
from ball_tracking.wasb_hrnet import WASB_CONFIG
from ball_tracking.wasb_infer import decode_heatmap_peak, preprocess_frame_triplet


def _write_frame(path: Path) -> None:
    cv2.imwrite(str(path), np.zeros((720, 1280, 3), dtype=np.uint8))


def test_preprocess_frame_triplet_shape(tmp_path: Path) -> None:
    paths = [tmp_path / f"frame_{i:05d}.jpg" for i in range(3)]
    for p in paths:
        _write_frame(p)

    input_tensor, inverse_transform = preprocess_frame_triplet(paths)

    assert input_tensor.shape == (1, 9, WASB_CONFIG["inp_height"], WASB_CONFIG["inp_width"])
    assert inverse_transform.shape == (2, 3)


def test_preprocess_frame_triplet_rejects_wrong_frame_count(tmp_path: Path) -> None:
    paths = [tmp_path / "frame_00000.jpg"]
    _write_frame(paths[0])

    with pytest.raises(ValueError, match="expected 3 frames"):
        preprocess_frame_triplet(paths)


def test_decode_heatmap_peak_finds_argmax_and_maps_back() -> None:
    heatmap = np.zeros((288, 512), dtype=np.float32)
    heatmap[144, 256] = 0.9  # center of the model's output space
    inverse_transform = get_frame_transform(720, 1280, (512, 288), inv=True)

    point = decode_heatmap_peak(heatmap, inverse_transform, score_threshold=0.5)

    assert point is not None
    assert point == pytest.approx([640.0, 360.0], abs=2.0)  # back to frame center


def test_decode_heatmap_peak_returns_none_below_threshold() -> None:
    heatmap = np.full((288, 512), 0.1, dtype=np.float32)
    inverse_transform = get_frame_transform(720, 1280, (512, 288), inv=True)

    assert decode_heatmap_peak(heatmap, inverse_transform, score_threshold=0.5) is None
