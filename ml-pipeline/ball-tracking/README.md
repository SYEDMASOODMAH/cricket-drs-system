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

## Pretrained-weights experiment: WASB-SBDT (zero-shot, no fine-tuning)

Researched public ball-tracking repos to see if a pretrained small-ball detector could shortcut the
need for hundreds more labeled clips. Most weren't usable (no license, wrong sport/camera, or "bounce
detection" that was just a `print()` statement — see commit history for the full repo-by-repo review).
The one genuine lead: [WASB-SBDT](https://github.com/nttcom/WASB-SBDT) (MIT licensed), which ships a
tennis-specific pretrained checkpoint (`wasb_tennis_best.pth.tar`) for an HRNet-based small-ball detector
— tennis being the closest public pretrained option to a cricket ball (small, fast, similar size).

**What we did:** upstream only ships evaluation code, not training (`GET_STARTED.md` says training is
"TBA"), and their inference code hard-codes `assert 0, 'device=cpu not supported'` — it refuses to run
without a GPU, which we don't have. So instead of using their code, `wasb_hrnet.py` is our own from-scratch
port of just the HRNet architecture (MIT-licensed upstream, see that file's docstring for attribution),
with its config reverse-derived directly from the downloaded checkpoint's own tensor shapes rather than
guessed — confirmed correct because `load_pretrained_hrnet()` loads all 428 weight tensors with
`strict=True`, which fails loudly on any mismatch. `wasb_affine.py` ports the exact preprocessing warp
upstream uses (not a plain resize), and `wasb_infer.py` wires up preprocessing → model → heatmap-peak
decoding. The checkpoint itself isn't committed (third-party binary artifact, like the rest of
`dataset/`) — download it from the MIT-licensed repo's `MODEL_ZOO.md` link if you want to rerun this.

**Result (zero-shot, no fine-tuning, 8 real labeled frames across one clip):**

| frame | predicted error |
|---|---|
| 142 | 55px |
| 145 | 393px |
| 148 | **3px** |
| 151 | 267px |
| 154 | 151px |
| 157 | no detection above threshold |
| 160 | 542px |
| 163 | no detection above threshold |

**Honest takeaway:** this is a genuinely different failure mode than `BallCenterNet` above, in a way
that matters. Our from-scratch CNN collapsed to predicting almost the same point regardless of input —
it never learned to look at the frame. WASB's predictions vary a lot frame to frame, proving it's
actually responding to image content, not just memorizing a position. But zero-shot accuracy on cricket
footage is inconsistent (one near-perfect hit, several misses of 150-540px) — tracing one repeated bad
prediction back to its source frame showed it was keying on the scalloped net-draping fabric in the
background (a bright, curved shape against a darker background), not the ball. That's real domain shift:
it learned "round bright blob," which a tennis ball also is, but so is part of our indoor-nets backdrop.

**What this means for next steps:** a pretrained backbone is a more promising *starting point* than
training from scratch (it's not throwing away an existing visual prior the way `BallCenterNet` had to
build one from zero), but upstream gives us no fine-tuning code — getting real value out of this means
writing our own training loop around `wasb_hrnet.HRNet`, reusing the label/frame-cache data loading
already built for `BallCenterNet`. That's a real, scoped follow-up, not yet attempted here.
