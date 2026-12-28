from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import torch
from ball_tracking.dataset import BallSample
from ball_tracking.wasb_heatmap_dataset import (
    OUTPUT_SIZE,
    WasbHeatmapDataset,
    build_triplet_samples,
    render_gaussian_heatmap,
)
from ball_tracking.wasb_hrnet import WASB_CONFIG


def _write_frame(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), np.zeros((720, 1280, 3), dtype=np.uint8))


def test_render_gaussian_heatmap_peaks_at_center_and_has_right_shape() -> None:
    heatmap = render_gaussian_heatmap((100.0, 50.0), output_size=(200, 100))

    assert heatmap.shape == (100, 200)
    assert heatmap[50, 100] == 1.0
    assert heatmap[50, 100] > heatmap[50, 90]  # decays away from center
    assert heatmap.min() >= 0.0


def test_build_triplet_samples_keeps_only_frames_with_both_neighbors_cached(tmp_path: Path) -> None:
    clip_dir = tmp_path / "clip-a"
    for i in (1, 2, 3):
        _write_frame(clip_dir / f"frame_{i:05d}.jpg")
    # frame 1 has no frame_00000 neighbor -> dropped. frame 2 has both -> kept.
    samples = [
        BallSample(clip_stem="clip-a", frame_index=1, image_path=clip_dir / "frame_00001.jpg", center_x=10, center_y=10),
        BallSample(clip_stem="clip-a", frame_index=2, image_path=clip_dir / "frame_00002.jpg", center_x=20, center_y=20),
    ]

    triplets = build_triplet_samples(samples)

    assert len(triplets) == 1
    assert triplets[0].center_x == 20
    assert triplets[0].frame_paths == (
        clip_dir / "frame_00001.jpg",
        clip_dir / "frame_00002.jpg",
        clip_dir / "frame_00003.jpg",
    )


def test_heatmap_dataset_item_shapes(tmp_path: Path) -> None:
    clip_dir = tmp_path / "clip-a"
    for i in (1, 2, 3):
        _write_frame(clip_dir / f"frame_{i:05d}.jpg")
    samples = [
        BallSample(clip_stem="clip-a", frame_index=2, image_path=clip_dir / "frame_00002.jpg", center_x=640, center_y=360),
    ]
    triplets = build_triplet_samples(samples)
    dataset = WasbHeatmapDataset(triplets)

    input_tensor, heatmap = dataset[0]

    assert input_tensor.shape == (3 * WASB_CONFIG["frames_in"], WASB_CONFIG["inp_height"], WASB_CONFIG["inp_width"])
    assert heatmap.shape == (OUTPUT_SIZE[1], OUTPUT_SIZE[0])
    assert isinstance(input_tensor, torch.Tensor)
    assert isinstance(heatmap, torch.Tensor)
