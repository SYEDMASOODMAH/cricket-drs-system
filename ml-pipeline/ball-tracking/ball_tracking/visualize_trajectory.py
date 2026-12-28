"""Draws the model's predicted ball-position trajectory across a whole clip,
frame by frame, as a visual feasibility check. Run with:

    python -m ball_tracking.visualize_trajectory <clip-stem> <output.jpg> [checkpoint.pt]

Predicts on every frame in the clip (not just the ones a human labeled), to
show what the model's implied trajectory looks like end to end. Compare the
orange (predicted) line against the green (human-labeled) one — the gap
between them is the real, honest measure of where this POC stands, not the
single pixel-error number in README.md alone.
"""

from __future__ import annotations

import json
import sys
from itertools import pairwise
from pathlib import Path

import cv2
import numpy as np
import torch

from ball_tracking.dataset import FRAME_CACHE_DIR, LABELS_DIR
from ball_tracking.model import INPUT_HEIGHT, INPUT_WIDTH, BallCenterNet


def predict_trajectory(model: BallCenterNet, frame_paths: list[Path]) -> list[tuple[float, float]]:
    """Runs the model on every given frame, returning (x, y) in that frame's
    own original pixel coordinates (not normalized)."""
    model.eval()
    points = []
    with torch.no_grad():
        for frame_path in frame_paths:
            image = cv2.imread(str(frame_path))
            if image is None:
                raise OSError(f"failed to read {frame_path}")
            height, width = image.shape[:2]
            resized = cv2.resize(image, (INPUT_WIDTH, INPUT_HEIGHT))
            resized = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
            tensor = torch.from_numpy(np.ascontiguousarray(resized)).permute(2, 0, 1).float() / 255.0
            prediction = model(tensor.unsqueeze(0))[0]
            points.append((prediction[0].item() * width, prediction[1].item() * height))
    return points


def _draw_polyline(image: np.ndarray, points: list[tuple[float, float]], color: tuple[int, int, int]) -> None:
    int_points = [(round(x), round(y)) for x, y in points]
    for a, b in pairwise(int_points):
        cv2.line(image, a, b, color, 2)
    for x, y in int_points:
        cv2.circle(image, (x, y), 3, color, -1)


def main(clip_stem: str, output_path: str, checkpoint_path: str = "ball_center_poc.pt") -> None:
    clip_frame_dir = FRAME_CACHE_DIR / clip_stem
    frame_paths = sorted(clip_frame_dir.glob("frame_*.jpg"))
    if not frame_paths:
        raise FileNotFoundError(f"no cached frames for {clip_stem} under {clip_frame_dir}")

    model = BallCenterNet()
    model.load_state_dict(torch.load(checkpoint_path, map_location="cpu"))
    predicted = predict_trajectory(model, frame_paths)

    label_data = json.loads((LABELS_DIR / f"{clip_stem}.json").read_text())
    human_labeled = sorted(
        (int(k), v["x"] + v["w"] / 2, v["y"] + v["h"] / 2)
        for k, v in label_data["labels"].items()
        if v.get("visible") is not False and "x" in v
    )

    background_path = frame_paths[len(frame_paths) // 2]
    background = cv2.imread(str(background_path))
    if background is None:
        raise OSError(f"failed to read {background_path}")
    _draw_polyline(background, [(x, y) for _, x, y in human_labeled], color=(46, 158, 91))  # green, BGR
    _draw_polyline(background, predicted, color=(35, 166, 245))  # orange, BGR
    cv2.putText(background, "green = human-labeled, orange = model-predicted", (10, 25),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
    cv2.imwrite(output_path, background)
    print(f"wrote {output_path}")
    print(f"{len(human_labeled)} human-labeled points, {len(predicted)} model predictions "
          f"(one per frame, {len(frame_paths)} frames total)")


if __name__ == "__main__":
    main(*sys.argv[1:])
