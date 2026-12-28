from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from ball_tracking.model import BallCenterNet
from ball_tracking.visualize_trajectory import _draw_polyline, predict_trajectory


def test_predict_trajectory_returns_one_point_per_frame(tmp_path: Path) -> None:
    frame_paths = []
    for i in range(3):
        path = tmp_path / f"frame_{i:05d}.jpg"
        cv2.imwrite(str(path), np.zeros((720, 1280, 3), dtype=np.uint8))
        frame_paths.append(path)
    model = BallCenterNet()

    points = predict_trajectory(model, frame_paths)

    assert len(points) == 3
    for x, y in points:
        assert 0 <= x <= 1280
        assert 0 <= y <= 720


def test_draw_polyline_handles_single_point_without_crashing() -> None:
    image = np.zeros((100, 100, 3), dtype=np.uint8)

    _draw_polyline(image, [(50.0, 50.0)], color=(0, 255, 0))

    assert image.any()  # the dot was actually drawn, not a silent no-op
