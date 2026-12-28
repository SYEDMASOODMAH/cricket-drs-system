from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from ball_tracking.filter_external_dataset import filter_yolo_dataset


def _write_example(split_dir: Path, name: str, label_line: str | None) -> None:
    images_dir = split_dir / "images"
    labels_dir = split_dir / "labels"
    images_dir.mkdir(parents=True, exist_ok=True)
    labels_dir.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(images_dir / f"{name}.jpg"), np.zeros((100, 100, 3), dtype=np.uint8))
    if label_line is not None:
        (labels_dir / f"{name}.txt").write_text(label_line)


def test_filter_keeps_small_ball_and_excludes_close_up_and_unlabeled(tmp_path: Path) -> None:
    source = tmp_path / "source"
    _write_example(source / "train", "small_ball", "0 0.5 0.5 0.02 0.02")  # area 0.0004 -- real in-scene shot
    _write_example(source / "train", "close_up", "0 0.5 0.5 0.6 0.6")  # area 0.36 -- studio/product shot
    _write_example(source / "valid", "no_label", None)  # missing label file entirely
    _write_example(source / "valid", "empty_label", "")  # label file present but empty

    dest = tmp_path / "dest"
    stats = filter_yolo_dataset(source, dest, area_fraction_threshold=0.05)

    assert stats.kept == 1
    assert stats.excluded_too_large == 1
    assert stats.excluded_no_label == 2
    assert (dest / "images" / "small_ball.jpg").exists()
    assert (dest / "labels" / "small_ball.txt").exists()
    assert not (dest / "images" / "close_up.jpg").exists()


def test_filter_pools_multiple_splits_into_one_destination(tmp_path: Path) -> None:
    source = tmp_path / "source"
    _write_example(source / "train", "a", "0 0.1 0.1 0.01 0.01")
    _write_example(source / "valid", "b", "0 0.2 0.2 0.01 0.01")
    _write_example(source / "test", "c", "0 0.3 0.3 0.01 0.01")

    dest = tmp_path / "dest"
    stats = filter_yolo_dataset(source, dest)

    assert stats.kept == 3
    assert {p.name for p in (dest / "images").iterdir()} == {"a.jpg", "b.jpg", "c.jpg"}
