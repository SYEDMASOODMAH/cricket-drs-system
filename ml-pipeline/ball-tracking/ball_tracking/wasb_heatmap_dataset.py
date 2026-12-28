"""Builds WASB HRNet training examples (3-frame input triplets + Gaussian
heatmap targets) from the same labeled data dataset.py already loads for
BallCenterNet. See train_wasb.py for how this feeds the fine-tuning loop.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import torch
from torch.utils.data import Dataset

from ball_tracking.dataset import BallSample
from ball_tracking.wasb_affine import affine_transform_point, get_frame_transform
from ball_tracking.wasb_hrnet import WASB_CONFIG
from ball_tracking.wasb_infer import preprocess_frame_triplet

OUTPUT_SIZE = (WASB_CONFIG["inp_width"], WASB_CONFIG["inp_height"])


@dataclass(frozen=True)
class TripletSample:
    frame_paths: tuple[Path, Path, Path]
    center_x: float
    center_y: float


def build_triplet_samples(samples: list[BallSample]) -> list[TripletSample]:
    """Pairs each labeled frame with its immediate cached neighbors to form
    the 3-frame input HRNet expects. Drops any sample whose neighbor isn't
    cached (the first/last frame of a clip, or a gap in the frame cache) --
    we only supervise the triplet's middle frame (see train_wasb.py), so a
    missing neighbor just means we can't build that one training example,
    not that the label itself is bad."""
    triplets = []
    for sample in samples:
        clip_dir = sample.image_path.parent
        before = clip_dir / f"frame_{sample.frame_index - 1:05d}.jpg"
        after = clip_dir / f"frame_{sample.frame_index + 1:05d}.jpg"
        if not before.exists() or not after.exists():
            continue
        triplets.append(
            TripletSample(
                frame_paths=(before, sample.image_path, after),
                center_x=sample.center_x,
                center_y=sample.center_y,
            )
        )
    return triplets


def read_frame_dimensions(path: Path) -> tuple[int, int]:
    image = cv2.imread(str(path))
    if image is None:
        raise OSError(f"failed to read {path}")
    return image.shape[0], image.shape[1]  # height, width


def render_gaussian_heatmap(center: tuple[float, float], output_size: tuple[int, int], sigma: float = 2.0) -> np.ndarray:
    """A small Gaussian blob peaking at 1.0 at `center` (in `output_size`'s
    own pixel coordinates), the standard keypoint-heatmap training target --
    matches what the model's sigmoid output is shaped to predict."""
    width, height = output_size
    cx, cy = center
    ys, xs = np.mgrid[0:height, 0:width]
    heatmap = np.exp(-((xs - cx) ** 2 + (ys - cy) ** 2) / (2 * sigma**2))
    return heatmap.astype(np.float32)


class WasbHeatmapDataset(Dataset[tuple[torch.Tensor, torch.Tensor]]):
    def __init__(self, triplets: list[TripletSample]) -> None:
        self.triplets = triplets

    def __len__(self) -> int:
        return len(self.triplets)

    def __getitem__(self, index: int) -> tuple[torch.Tensor, torch.Tensor]:
        triplet = self.triplets[index]
        input_tensor, _ = preprocess_frame_triplet(list(triplet.frame_paths))
        height, width = read_frame_dimensions(triplet.frame_paths[1])
        forward_transform = get_frame_transform(height, width, OUTPUT_SIZE)
        mapped = affine_transform_point(np.array([triplet.center_x, triplet.center_y], dtype=np.float32), forward_transform)
        heatmap = render_gaussian_heatmap((float(mapped[0]), float(mapped[1])), OUTPUT_SIZE)
        return input_tensor.squeeze(0), torch.from_numpy(heatmap)
