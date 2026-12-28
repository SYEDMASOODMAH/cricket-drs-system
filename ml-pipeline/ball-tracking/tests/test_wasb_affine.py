from __future__ import annotations

import numpy as np
import pytest
from ball_tracking.wasb_affine import affine_transform_point, get_frame_transform


def test_forward_then_inverse_transform_round_trips() -> None:
    forward = get_frame_transform(720, 1280, (512, 288))
    inverse = get_frame_transform(720, 1280, (512, 288), inv=True)

    original = np.array([640.0, 360.0])  # frame center
    warped = affine_transform_point(original, forward)
    recovered = affine_transform_point(warped, inverse)

    assert recovered == pytest.approx(original, abs=1.0)


def test_frame_center_maps_to_output_center() -> None:
    forward = get_frame_transform(720, 1280, (512, 288))

    mapped = affine_transform_point(np.array([640.0, 360.0]), forward)

    assert mapped == pytest.approx([256.0, 144.0], abs=1.0)
