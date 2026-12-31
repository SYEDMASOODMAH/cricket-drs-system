"""Turns filter_external_dataset.py's filtered YOLO-format output into
TripletSample input for Stage 2/3 WASB fine-tuning (see train_wasb.py).

These are single still images with no temporal neighbors, so the "before"/
"after" frame slots are just the same image repeated three times --
preprocess_frame_triplet loads each of the 3 input slots independently, so
this is a valid (if degenerate, zero-apparent-motion) input. We only ever
supervise the middle output channel anyway (same as every real triplet), so
the repeated side frames don't need to carry real motion information.

This is for the *train* split only -- held-out accuracy must stay measured
on our own labeled clips (see filter_external_dataset.py's docstring for why).
"""

from __future__ import annotations

import random
from pathlib import Path

import cv2

from ball_tracking.wasb_heatmap_dataset import TripletSample


def _first_box_pixel_center(label_path: Path, width: int, height: int) -> tuple[float, float] | None:
    for line in label_path.read_text().splitlines():
        parts = line.split()
        if len(parts) < 5:
            continue
        cx, cy = float(parts[1]), float(parts[2])
        return cx * width, cy * height
    return None


def build_external_triplets(source_dirs: list[Path], max_samples: int | None = None, seed: int = 0) -> list[TripletSample]:
    """source_dirs: filter_external_dataset.py's <dest dir>s, each holding
    pooled images/ + labels/ (YOLO normalized boxes). Randomly downsamples to
    max_samples (uniformly across all source_dirs combined) when given --
    the filtered external pool is far larger than our own labeled data, so
    an unlimited mix would make each epoch dominated by it."""
    triplets = []
    for source_dir in source_dirs:
        images_dir = source_dir / "images"
        labels_dir = source_dir / "labels"
        for image_path in sorted(images_dir.iterdir()):
            label_path = labels_dir / (image_path.stem + ".txt")
            if not label_path.exists():
                continue
            image = cv2.imread(str(image_path))
            if image is None:
                continue
            height, width = image.shape[:2]
            center = _first_box_pixel_center(label_path, width, height)
            if center is None:
                continue
            triplets.append(
                TripletSample(
                    frame_paths=(image_path, image_path, image_path),
                    center_x=center[0],
                    center_y=center[1],
                )
            )

    if max_samples is not None and len(triplets) > max_samples:
        triplets = random.Random(seed).sample(triplets, max_samples)
    return triplets
