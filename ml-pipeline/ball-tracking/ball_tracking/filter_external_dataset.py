"""Filters third-party YOLO-format cricket-ball datasets (Kaggle, Roboflow --
see README.md's "Pretrained-weights experiment" section) down to images that
actually look like our use case: a small ball within a larger scene, not a
close-up product/studio photo of a ball filling most of the frame.

Those close-up shots are a real, sizeable fraction of both source datasets
(confirmed by eye -- product listing photos, stock photography, isolated
studio shots) and would teach the wrong prior if trained on directly: our
own footage never has the ball anywhere near that large in frame. The ball's
own YOLO bounding-box area as a fraction of the image turns out to separate
the two cleanly -- checked against 80-image random samples from both
datasets, real in-scene shots cluster under ~0.02 and close-up shots jump
straight to ~0.24+, with nothing in between.

Only ever used to build *training* examples for a later fine-tuning run --
the held-out validation split must stay our own labeled clips only, so this
external data's accuracy on itself is never a meaningful metric.

Run with:
    python -m ball_tracking.filter_external_dataset <source dir> <dest dir> [--threshold 0.05]

<source dir> is a YOLO-format dataset root (train/valid/test subfolders,
each with images/ and labels/). All qualifying images across every split
found are pooled into a single <dest dir>/images + <dest dir>/labels.
"""

from __future__ import annotations

import argparse
import shutil
from dataclasses import dataclass
from pathlib import Path

DEFAULT_AREA_FRACTION_THRESHOLD = 0.05


@dataclass(frozen=True)
class FilterStats:
    kept: int
    excluded_too_large: int
    excluded_no_label: int


def _label_boxes_area_fractions(label_path: Path) -> list[float]:
    fractions = []
    for line in label_path.read_text().splitlines():
        parts = line.split()
        if len(parts) < 5:
            continue
        width, height = float(parts[3]), float(parts[4])
        fractions.append(width * height)
    return fractions


def filter_yolo_dataset(source_dir: Path, dest_dir: Path, area_fraction_threshold: float = DEFAULT_AREA_FRACTION_THRESHOLD) -> FilterStats:
    dest_images = dest_dir / "images"
    dest_labels = dest_dir / "labels"
    dest_images.mkdir(parents=True, exist_ok=True)
    dest_labels.mkdir(parents=True, exist_ok=True)

    kept = 0
    excluded_too_large = 0
    excluded_no_label = 0

    for images_dir in source_dir.glob("*/images"):
        labels_dir = images_dir.parent / "labels"
        for image_path in sorted(images_dir.iterdir()):
            label_path = labels_dir / (image_path.stem + ".txt")
            if not label_path.exists():
                excluded_no_label += 1
                continue
            fractions = _label_boxes_area_fractions(label_path)
            if not fractions:
                excluded_no_label += 1
                continue
            if max(fractions) >= area_fraction_threshold:
                excluded_too_large += 1
                continue
            shutil.copy2(image_path, dest_images / image_path.name)
            shutil.copy2(label_path, dest_labels / label_path.name)
            kept += 1

    return FilterStats(kept=kept, excluded_too_large=excluded_too_large, excluded_no_label=excluded_no_label)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_dir", type=Path)
    parser.add_argument("dest_dir", type=Path)
    parser.add_argument("--threshold", type=float, default=DEFAULT_AREA_FRACTION_THRESHOLD)
    args = parser.parse_args()
    stats = filter_yolo_dataset(args.source_dir, args.dest_dir, args.threshold)
    print(f"kept {stats.kept}, excluded {stats.excluded_too_large} too-large (studio/product shots), "
          f"excluded {stats.excluded_no_label} with no usable label")
