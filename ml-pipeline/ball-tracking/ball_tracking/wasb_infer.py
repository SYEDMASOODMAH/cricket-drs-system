"""Runs the pretrained WASB-SBDT tennis-ball detector (wasb_hrnet.HRNet) on
real frame triplets, to test how well a model pretrained on a *different*
sport/ball/camera transfers to our cricket footage with zero fine-tuning.
This is a feasibility check, not a finished integration -- see
README.md's Results section for what it actually found.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import torch

from ball_tracking.wasb_affine import affine_transform_point, get_frame_transform
from ball_tracking.wasb_hrnet import WASB_CONFIG, HRNet

IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


def _load_and_warp(frame_path: Path, output_size: tuple[int, int], transform: np.ndarray) -> np.ndarray:
    image = cv2.imread(str(frame_path))
    if image is None:
        raise OSError(f"failed to read {frame_path}")
    warped = cv2.warpAffine(image, transform, output_size, flags=cv2.INTER_LINEAR)
    rgb = cv2.cvtColor(warped, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
    normalized = (rgb - IMAGENET_MEAN) / IMAGENET_STD
    return normalized.transpose(2, 0, 1)  # HWC -> CHW


def preprocess_frame_triplet(frame_paths: list[Path]) -> tuple[torch.Tensor, np.ndarray]:
    """frame_paths must be exactly 3 consecutive frames (WASB_CONFIG's
    frames_in). Returns the (1, 9, H, W) model input and the inverse affine
    transform needed to map predictions back to the original frame's pixels."""
    if len(frame_paths) != WASB_CONFIG["frames_in"]:
        raise ValueError(f"expected {WASB_CONFIG['frames_in']} frames, got {len(frame_paths)}")

    first_frame = cv2.imread(str(frame_paths[0]))
    if first_frame is None:
        raise OSError(f"failed to read {frame_paths[0]}")
    source_height, source_width = first_frame.shape[:2]
    output_size = (WASB_CONFIG["inp_width"], WASB_CONFIG["inp_height"])
    forward_transform = get_frame_transform(source_height, source_width, output_size)
    inverse_transform = get_frame_transform(source_height, source_width, output_size, inv=True)

    channels = [_load_and_warp(p, output_size, forward_transform) for p in frame_paths]
    stacked = np.concatenate(channels, axis=0)  # (9, H, W)
    return torch.from_numpy(stacked).unsqueeze(0).float(), inverse_transform


def decode_heatmap_peak(heatmap: np.ndarray, inverse_transform: np.ndarray, score_threshold: float = 0.5) -> tuple[float, float] | None:
    """Simplest possible decode (argmax of the sigmoid heatmap), mapped back
    to original-frame pixel coordinates. Returns None if nothing scores
    above score_threshold (the model found no ball-like peak)."""
    if heatmap.max() < score_threshold:
        return None
    y, x = np.unravel_index(np.argmax(heatmap), heatmap.shape)
    mapped = affine_transform_point(np.array([x, y], dtype=np.float32), inverse_transform)
    return float(mapped[0]), float(mapped[1])


def predict_on_triplet(model: HRNet, frame_paths: list[Path], score_threshold: float = 0.5) -> tuple[float, float] | None:
    """Runs inference for the middle frame of a 3-frame window and returns
    its predicted (x, y) in that frame's own original pixel coordinates, or
    None if the model found nothing above score_threshold."""
    input_tensor, inverse_transform = preprocess_frame_triplet(frame_paths)
    with torch.no_grad():
        output = model(input_tensor)[0]  # out_scales == [0]
    heatmap = torch.sigmoid(output)[0, 1].numpy()  # middle (2nd) of the 3 output frames
    return decode_heatmap_peak(heatmap, inverse_transform, score_threshold)
