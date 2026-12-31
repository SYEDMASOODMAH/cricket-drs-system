from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from ball_tracking.external_heatmap_dataset import build_external_triplets


def _write_example(source_dir: Path, name: str, label_line: str | None, size: tuple[int, int] = (100, 200)) -> None:
    height, width = size
    images_dir = source_dir / "images"
    labels_dir = source_dir / "labels"
    images_dir.mkdir(parents=True, exist_ok=True)
    labels_dir.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(images_dir / f"{name}.jpg"), np.zeros((height, width, 3), dtype=np.uint8))
    if label_line is not None:
        (labels_dir / f"{name}.txt").write_text(label_line)


def test_build_external_triplets_denormalizes_box_center_and_repeats_image(tmp_path: Path) -> None:
    source = tmp_path / "filtered"
    _write_example(source, "ball", "0 0.25 0.75 0.02 0.02", size=(100, 200))  # height=100, width=200

    triplets = build_external_triplets([source])

    assert len(triplets) == 1
    triplet = triplets[0]
    assert triplet.frame_paths[0] == triplet.frame_paths[1] == triplet.frame_paths[2]
    assert triplet.center_x == 0.25 * 200
    assert triplet.center_y == 0.75 * 100


def test_build_external_triplets_skips_missing_or_empty_labels(tmp_path: Path) -> None:
    source = tmp_path / "filtered"
    _write_example(source, "no_label", None)
    _write_example(source, "empty_label", "")
    _write_example(source, "good", "0 0.5 0.5 0.01 0.01")

    triplets = build_external_triplets([source])

    assert len(triplets) == 1


def test_build_external_triplets_respects_max_samples(tmp_path: Path) -> None:
    source = tmp_path / "filtered"
    for i in range(10):
        _write_example(source, f"ball_{i}", "0 0.5 0.5 0.01 0.01")

    triplets = build_external_triplets([source], max_samples=3, seed=0)

    assert len(triplets) == 3
