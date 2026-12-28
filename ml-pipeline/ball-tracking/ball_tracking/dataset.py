"""Loads labeled ball positions from tools/labeling's output into training samples.

This reads the same files the labeling tool (tools/labeling/server.py) writes:
dataset/labels/<clip-stem>.json for positions, dataset/.frame-cache/<clip-stem>/
for the extracted frame images. See ml-pipeline/tools/labeling/README.md for the
label JSON schema.
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass
from pathlib import Path

DATASET_DIR = Path(__file__).resolve().parent.parent.parent / "dataset"
LABELS_DIR = DATASET_DIR / "labels"
FRAME_CACHE_DIR = DATASET_DIR / ".frame-cache"


@dataclass(frozen=True)
class BallSample:
    clip_stem: str
    frame_index: int
    image_path: Path
    # Ball center, in the original frame's own pixel coordinates (not
    # normalized) — matches what tools/labeling saves (top-left x/y + w/h).
    center_x: float
    center_y: float


def load_samples(
    labels_dir: Path = LABELS_DIR, frame_cache_dir: Path = FRAME_CACHE_DIR
) -> list[BallSample]:
    """Collects every visible-labeled frame across all clips as one flat list.

    Skips entries marked not-visible (no ball to regress to) and any frame
    whose cached image is missing (e.g. the cache was cleared after labeling).
    """
    samples: list[BallSample] = []
    for label_file in sorted(labels_dir.glob("*.json")):
        data = json.loads(label_file.read_text())
        clip_stem = label_file.stem
        clip_frame_dir = frame_cache_dir / clip_stem
        for frame_key, label in data["labels"].items():
            if label.get("visible") is False or "x" not in label:
                continue
            frame_index = int(frame_key)
            image_path = clip_frame_dir / f"frame_{frame_index:05d}.jpg"
            if not image_path.exists():
                continue
            samples.append(
                BallSample(
                    clip_stem=clip_stem,
                    frame_index=frame_index,
                    image_path=image_path,
                    center_x=label["x"] + label["w"] / 2,
                    center_y=label["y"] + label["h"] / 2,
                )
            )
    return samples


def split_by_clip(
    samples: list[BallSample], val_fraction: float = 0.2, seed: int = 0
) -> tuple[list[BallSample], list[BallSample]]:
    """Splits by whole clip, not by frame.

    Adjacent frames within a clip are near-duplicates (same lighting, same
    delivery, ball a few pixels apart) — splitting by frame would let the
    validation set leak near-copies of training frames, making held-out
    accuracy look far better than the model's real generalization.
    """
    clip_stems = sorted({s.clip_stem for s in samples})
    rng = random.Random(seed)
    rng.shuffle(clip_stems)
    n_val = max(1, round(len(clip_stems) * val_fraction))
    val_clips = set(clip_stems[:n_val])
    train = [s for s in samples if s.clip_stem not in val_clips]
    val = [s for s in samples if s.clip_stem in val_clips]
    return train, val
