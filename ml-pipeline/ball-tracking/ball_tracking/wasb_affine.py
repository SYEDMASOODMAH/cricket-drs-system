"""Affine-transform helpers, ported from WASB-SBDT's src/utils/image.py
(https://github.com/nttcom/WASB-SBDT, MIT licensed), which in turn credits
Microsoft / Xingyi Zhou's CenterNet utilities. Needed because the model was
trained on frames warped this exact way (center-anchored, scaled to fit,
not a plain resize) -- using cv2.resize instead would feed it
out-of-distribution input.
"""

from __future__ import annotations

import cv2
import numpy as np


def _get_3rd_point(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    direct = a - b
    return b + np.array([-direct[1], direct[0]], dtype=np.float32)


def _get_dir(src_point: list[float], rot_rad: float) -> list[float]:
    sn, cs = np.sin(rot_rad), np.cos(rot_rad)
    return [src_point[0] * cs - src_point[1] * sn, src_point[0] * sn + src_point[1] * cs]


def get_affine_transform(
    center: np.ndarray, scale: float, output_size: tuple[int, int], inv: bool = False
) -> np.ndarray:
    scale_arr = np.array([scale, scale], dtype=np.float32)
    dst_w, dst_h = output_size
    src_dir = _get_dir([0, scale_arr[0] * -0.5], 0.0)
    dst_dir = np.array([0, dst_w * -0.5], np.float32)

    src = np.zeros((3, 2), dtype=np.float32)
    dst = np.zeros((3, 2), dtype=np.float32)
    src[0, :] = center
    src[1, :] = center + src_dir
    dst[0, :] = [dst_w * 0.5, dst_h * 0.5]
    dst[1, :] = np.array([dst_w * 0.5, dst_h * 0.5], np.float32) + dst_dir
    src[2, :] = _get_3rd_point(src[0, :], src[1, :])
    dst[2, :] = _get_3rd_point(dst[0, :], dst[1, :])

    if inv:
        return cv2.getAffineTransform(dst.astype(np.float32), src.astype(np.float32))
    return cv2.getAffineTransform(src.astype(np.float32), dst.astype(np.float32))


def get_frame_transform(frame_height: int, frame_width: int, output_size: tuple[int, int], inv: bool = False) -> np.ndarray:
    """The affine WASB-SBDT applies before feeding a frame to the model:
    centered on the frame, scaled by its longer side, warped to output_size."""
    center = np.array([frame_width / 2.0, frame_height / 2.0], dtype=np.float32)
    scale = max(frame_height, frame_width) * 1.0
    return get_affine_transform(center, scale, output_size, inv=inv)


def affine_transform_point(point: np.ndarray, transform: np.ndarray) -> np.ndarray:
    homogeneous = np.array([point[0], point[1], 1.0], dtype=np.float32)
    return (transform @ homogeneous)[:2]
