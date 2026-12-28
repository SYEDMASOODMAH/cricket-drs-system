"""Runs the pretrained WASB model (zero-shot, no fine-tuning -- see
README.md's Results section) across a whole clip and writes an output
video with the predicted ball position drawn on every frame, plus a
fading trail of recent predictions so you can see the implied trajectory
as it plays.

NOT real-time: CPU inference is roughly 1s/frame (see README's benchmark),
so a ~7s clip takes a few minutes to *process*, but the output video
itself plays back at normal speed once written.

Usage:
    python -m ball_tracking.wasb_video_demo <clip-stem> <output.mp4> [--checkpoint path] [--max-frames N]

<clip-stem> is a clip already in dataset/.frame-cache/ (anything the
labeling tool has opened at least once). Pass --max-frames to process
only the clip's first N frames for a quick preview instead of the whole
thing.
"""

from __future__ import annotations

import argparse
from collections import deque
from pathlib import Path

import cv2

from ball_tracking.dataset import FRAME_CACHE_DIR
from ball_tracking.wasb_hrnet import load_pretrained_hrnet
from ball_tracking.wasb_infer import predict_on_triplet

DEFAULT_CHECKPOINT = Path(r"C:\Users\s_mas\Downloads\wasb_tennis_best.pth.tar")
TRAIL_LENGTH = 15  # how many recent predictions stay visible as a fading line


def main(clip_stem: str, output_path: str, checkpoint_path: Path = DEFAULT_CHECKPOINT, max_frames: int | None = None, fps: float = 15.0) -> None:
    frame_dir = FRAME_CACHE_DIR / clip_stem
    frame_paths = sorted(frame_dir.glob("frame_*.jpg"))
    if not frame_paths:
        raise FileNotFoundError(f"no cached frames for {clip_stem} under {frame_dir}")
    if max_frames is not None:
        frame_paths = frame_paths[:max_frames]

    model = load_pretrained_hrnet(checkpoint_path)

    first_frame = cv2.imread(str(frame_paths[0]))
    if first_frame is None:
        raise OSError(f"failed to read {frame_paths[0]}")
    height, width = first_frame.shape[:2]
    fourcc = cv2.VideoWriter.fourcc(*"mp4v")
    writer = cv2.VideoWriter(output_path, fourcc, fps, (width, height))

    trail: deque[tuple[int, int]] = deque(maxlen=TRAIL_LENGTH)
    total = len(frame_paths)

    for i, frame_path in enumerate(frame_paths):
        frame = cv2.imread(str(frame_path))
        if frame is None:
            raise OSError(f"failed to read {frame_path}")

        if 0 < i < total - 1:
            triplet = [frame_paths[i - 1], frame_path, frame_paths[i + 1]]
            prediction = predict_on_triplet(model, triplet, score_threshold=0.1)
            if prediction is not None:
                trail.append((round(prediction[0]), round(prediction[1])))

        for j, (x, y) in enumerate(trail):
            alpha = (j + 1) / len(trail)
            color = (0, int(166 * alpha), int(245 * alpha))  # fading orange, BGR
            cv2.circle(frame, (x, y), 4, color, -1)
        if len(trail) >= 2:
            for a, b in zip(trail, list(trail)[1:]):
                cv2.line(frame, a, b, (0, 140, 220), 1)

        cv2.putText(frame, f"frame {i + 1}/{total} (WASB zero-shot, no fine-tuning)", (10, 25),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
        writer.write(frame)

        if (i + 1) % 20 == 0 or i == total - 1:
            print(f"processed {i + 1}/{total} frames")

    writer.release()
    print(f"wrote {output_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clip_stem")
    parser.add_argument("output_path")
    parser.add_argument("--checkpoint", type=Path, default=DEFAULT_CHECKPOINT)
    parser.add_argument("--max-frames", type=int, default=None)
    parser.add_argument("--fps", type=float, default=15.0)
    args = parser.parse_args()
    main(args.clip_stem, args.output_path, args.checkpoint, args.max_frames, args.fps)
