# ball-tracking

**Status:** feasibility POC only (Phase 0 per `docs/phases.md` — this is explicitly *not* Phase 3's
production ball-tracking service; see that doc for the gate this needs to clear first).

See `/docs/architecture.md` Section 8/9 for this component's eventual production role — a YOLO-class
per-frame detector feeding multi-view triangulation. This POC is a single, much smaller CNN that just
proves the training mechanics (real data loading, a real held-out split, a real training loop, an
honestly-reported accuracy number) work end to end on the dataset collected so far.

## Setup

```
cd ml-pipeline
pip install -e ".[dev]"
```

## Test

```
pytest ball-tracking/tests
```

Tests use synthetic images and cover the data-loading/splitting logic and the model's training
mechanics (a fast sanity check that gradients actually reduce loss) — they do not re-run the real
training job below, which uses the actual labeled dataset and takes several minutes on CPU.

## Train

```
cd ball-tracking
python -m ball_tracking.train
```

Reads every labeled frame from `../dataset/labels/*.json` + `../dataset/.frame-cache/`, splits by
**clip** (not by frame — adjacent frames in a clip are near-duplicates, so splitting by frame would
leak near-copies of training data into validation and make held-out accuracy look artificially good),
trains `BallCenterNet` (`ball_tracking/model.py`) to regress the ball's center position, and reports
mean pixel error on clips it never trained on.

## Results (run on 2026-12-27, 37 labeled clips / 968 labeled frames)

| Approach | Held-out mean pixel error (1280x720 frame) |
|---|---|
| Always predict the dataset's average ball position | 104.2px |
| Trained `BallCenterNet` (best epoch of 30) | 86.7px |

**What this actually shows:** the model does better than a trivial constant-position guess, but only by
about 17%. For context, the ball itself is ~16-24px across in these frames — an 87px average error means
predictions land in the right general region, not on the ball.

**Confirmed, not just suspected:** `visualize_trajectory.py` runs the trained model on every frame of a
held-out clip and draws the resulting line. At a glance it tracks the real (human-labeled) trajectory
reasonably well — but checking individual predictions frame by frame (including frames well before the
ball is bowled and well after it's been played) shows the model outputs nearly the same point
(~540-552, ~375-389 on a 1280x720 frame) almost regardless of what's actually in the frame. It isn't
genuinely localizing the ball per frame; it's mostly outputting a fixed "likely position" that happens to
sit along the real path because every clip here shares the same camera angle and setup. The visual overlay
looks convincing before you check this — worth remembering if this checkpoint is ever eyeballed again
without re-running the per-frame-variance check in `visualize_trajectory.py`.

Training loss kept dropping every epoch (0.0097 → 0.0026), but held-out error did not improve
monotonically alongside it (it bottomed out around epoch 15-25, then got noisy/worse) — a standard
overfitting signature for ~37 clips, consistent with `docs/phases.md`'s >=500-labeled-clip Phase 0
threshold existing for a reason, not as an arbitrary number. `train.py` tracks and saves the best
validation epoch rather than the last one specifically because of this.

**Bottom line:** this is honest evidence the plumbing works (see Setup/Train above), and a real,
disclosed accuracy ceiling for the current data volume — not evidence of a usable ball tracker.
Re-running this exact script once more clips are collected is the natural next feasibility checkpoint.
