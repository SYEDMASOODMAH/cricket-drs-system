from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from ball_tracking.dataset import BallSample, load_samples, split_by_clip


def _write_frame(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), np.zeros((720, 1280, 3), dtype=np.uint8))


@pytest.fixture
def dataset_dirs(tmp_path: Path) -> tuple[Path, Path]:
    labels_dir = tmp_path / "labels"
    frame_cache_dir = tmp_path / ".frame-cache"
    labels_dir.mkdir()
    return labels_dir, frame_cache_dir


def test_load_samples_reads_visible_labels_with_cached_frames(dataset_dirs: tuple[Path, Path]) -> None:
    labels_dir, frame_cache_dir = dataset_dirs
    clip_stem = "clip-a"
    (labels_dir / f"{clip_stem}.json").write_text(
        json.dumps(
            {
                "clip": "clip-a.LRF",
                "fps": 30.0,
                "frame_count": 3,
                "labels": {
                    "1": {"x": 100, "y": 200, "w": 20, "h": 20, "visible": True},
                    "2": {"visible": False},
                },
            }
        )
    )
    _write_frame(frame_cache_dir / clip_stem / "frame_00001.jpg")
    # frame_00002 deliberately not written — not-visible anyway, shouldn't be read.

    samples = load_samples(labels_dir, frame_cache_dir)

    assert len(samples) == 1
    assert samples[0] == BallSample(
        clip_stem=clip_stem,
        frame_index=1,
        image_path=frame_cache_dir / clip_stem / "frame_00001.jpg",
        center_x=110.0,
        center_y=210.0,
    )


def test_load_samples_skips_label_with_no_cached_frame(dataset_dirs: tuple[Path, Path]) -> None:
    labels_dir, frame_cache_dir = dataset_dirs
    (labels_dir / "clip-b.json").write_text(
        json.dumps(
            {
                "clip": "clip-b.LRF",
                "fps": 30.0,
                "frame_count": 1,
                "labels": {"1": {"x": 0, "y": 0, "w": 10, "h": 10, "visible": True}},
            }
        )
    )
    # No frame image written for clip-b at all — the cache may have been
    # cleared independently of the label file.

    assert load_samples(labels_dir, frame_cache_dir) == []


def test_split_by_clip_never_puts_one_clips_frames_in_both_sides() -> None:
    samples = [
        BallSample(clip_stem=f"clip-{i}", frame_index=f, image_path=Path(f"clip-{i}/{f}.jpg"), center_x=0, center_y=0)
        for i in range(10)
        for f in range(5)
    ]

    train, val = split_by_clip(samples, val_fraction=0.2, seed=0)

    train_clips = {s.clip_stem for s in train}
    val_clips = {s.clip_stem for s in val}
    assert train_clips.isdisjoint(val_clips)
    assert len(train) + len(val) == len(samples)
    assert val_clips  # a real val split exists, not swallowed by rounding
