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
already built for `BallCenterNet`. See the next section for that follow-up.

## Fine-tuning WASB on our own data (Stage 1)

`train_wasb.py` fine-tunes the pretrained WASB HRNet on our own labeled frames: `wasb_heatmap_dataset.py`
builds the 3-frame input triplets HRNet expects and renders a Gaussian heatmap target at each label's
position (not direct x/y regression — heatmaps are the target shape the pretrained architecture and loss
already expect), and the training loop reuses the same best-epoch-checkpointing and held-out clip-split
discipline as `train.py`, reporting the identical mean-pixel-error metric so all three approaches below
are directly comparable.

```
cd ball-tracking
python -m ball_tracking.train_wasb --checkpoint <path to wasb_tennis_best.pth.tar>
```

**Result (run on 2026-12-29, same 968 labeled frames / 37 clips, 5 epochs, batch size 4):**

| Approach | Held-out mean pixel error (1280x720 frame) |
|---|---|
| Always predict the dataset's average ball position | 104.2px |
| Trained `BallCenterNet` from scratch (best epoch of 30) | 86.7px |
| WASB zero-shot (no fine-tuning) | wildly inconsistent, 3px–540px+ |
| **WASB fine-tuned on our data (best epoch of 5)** | **43.0px** |

Per-epoch held-out error: 93.3 → 57.2 → 56.4 → 46.8 → 43.0px — still dropping at epoch 5, not yet
plateaued/overfitting the way `BallCenterNet`'s from-scratch training did.

**Honest takeaway:** this is a real, roughly 2x improvement over the from-scratch CNN, and a much more
*consistent* one than the zero-shot result (a single stable number instead of hits and 500px+ misses).
This is the first result in this file that looks like it could plausibly anchor real ball tracking rather
than just prove the pipeline works — but it's still 5 epochs on ~740 training triplets, nowhere near
`docs/phases.md`'s >=500-clip Phase 0 threshold, and hasn't been checked frame-by-frame for the same kind
of "looks good at a glance but isn't really tracking" failure mode `BallCenterNet` turned out to have (see
`wasb_video_demo.py` for the same kind of visual spot-check that caught that one).

**Follow-up (run on 2026-12-30, same data, 15 epochs instead of 5):** training longer barely helped.

```
epoch  0   96.3px
epoch  4   43.2px   <- already basically at the floor
epoch  7   42.1px
epoch 12   41.8px   <- best of the run
epoch 14   42.1px
```

Best held-out error was 41.8px (epoch 12) — only ~1.2px better than the 5-epoch run's 43.0px, after 3x the
training time. This genuinely plateaued around epoch 4-7, unlike the "still dropping" read we had after
just 5 epochs. **The lever here isn't more epochs on this data — it's more/different data.** That's exactly
what the filtered external datasets below are for; this result is what justifies spending the time mixing
them in rather than just training longer again.

## External data for later fine-tuning stages (Kaggle / Roboflow)

`filter_external_dataset.py` filters third-party YOLO-format cricket-ball datasets down to images that
actually match our use case — a small ball within a larger scene — excluding close-up studio/product
photos that would teach the wrong prior (our footage never has the ball filling most of the frame). The
ball's own bounding-box area as a fraction of the image separates the two cleanly: real in-scene shots
cluster under ~0.02, close-up shots jump straight to ~0.24+, confirmed on 80-image random samples from
both sources before trusting it as a filter.

| Source | License | Total images | Kept (real, in-scene) | Excluded (studio/product) |
|---|---|---|---|---|
| [Kaggle cricket-ball-dataset-for-yolo](https://www.kaggle.com/datasets/kushagra3204/cricket-ball-dataset-for-yolo) | CC0 | 1,912 | 1,563 | 347 |
| [Roboflow new-ball-tracking](https://universe.roboflow.com/cricket-ball-tracking-dataset/new-ball-tracking) | CC BY 4.0 (attribution required) | 15,436 | 12,519 | 771 (+2,146 with no usable ball label) |

```
python -m ball_tracking.filter_external_dataset <source dir> <dest dir>
```

## Fine-tuning WASB with mixed external data (Stage 2)

`external_heatmap_dataset.py` turns the filtered external pool into `TripletSample`s for `train_wasb.py`:
each still image's own YOLO box becomes the label, and since there's no temporal neighbor, the "before"/
"after" input slots are just the same image repeated 3x (we only ever supervise the middle output channel
anyway). These are mixed into the **train** split only — held-out error is still measured on our own
labeled clips exclusively, same as Stage 1.

The filtered external pool (~14,072 images total) is ~19x our own 737 training triplets — mixing in all
of it would make each CPU-only epoch take ~34 hours. `train_wasb.py --external-limit` randomly caps it, so
the first real run used a 2-3x-own-size sample (1,500 external, chosen with the user) rather than the
full set:

```
python -m ball_tracking.train_wasb --checkpoint <wasb_tennis_best.pth.tar> --epochs 8 \
  --external-dir <kaggle_filtered> --external-dir <roboflow_filtered> --external-limit 1500 \
  --output wasb_finetuned_stage2.pt
```

**Result (2026-12-31, 8 epochs, 737 own + 1,500 external triplets/epoch):**

```
epoch 0   84.3px
epoch 1   69.6px
epoch 2   65.8px
epoch 3   61.6px
epoch 4   57.9px
epoch 5   53.5px
epoch 6   51.8px
epoch 7   50.1px   <- best of the run (still dropping, not plateaued)
```

Best held-out error was 50.1px — still *worse* than Stage 1's own-data-only best (41.8px), though well
ahead of the from-scratch `BallCenterNet` (86.7px). But the shape of the curve is the real finding: unlike
Stage 1 (which plateaued hard by epoch 4-7), this curve is still falling steadily (~2-4px/epoch) at epoch
7 — mixing in much more visually diverse data made the problem harder to fit in the same number of
epochs, as expected, but it hasn't been given the epochs it needs to show where it actually settles. This
result was genuinely inconclusive on its own: it could still overtake 41.8px with more training, or it
could plateau worse. Resuming the same checkpoint for 8 more epochs (same 737 own + 1,500 external mix,
same external sample) settled it:

```
epoch  8   48.2px   <- best of the resumed run
epoch  9   50.9px
epoch 10   51.2px
epoch 11   52.3px
epoch 12   48.0px   <- best overall (16 epochs total)
epoch 13   51.4px
epoch 14   49.4px
epoch 15   52.0px
```

Train BCE kept inching down (0.00068 → 0.00059) while held-out error just oscillated in the 48-52px band —
it has genuinely plateaued, not "still improving." **Conclusion: this mix doesn't help.** Best held-out
error across all 16 epochs was 48.0px, which is *worse* than Stage 1's own-data-only floor (41.8px),
despite 2x the unique training examples per epoch. Plausible reasons: the external images' domain (broadcast
overlays, different cameras/lighting/ball types) may be different enough from our nets footage that mixing
it in dilutes rather than helps, and/or the repeated-frame triplets (no real inter-frame motion, unlike
every genuine sample) teach a subtly different, less motion-sensitive representation. **Stage 1's
`wasb_finetuned_15ep.pt` (41.8px) remains the best model.** Things not yet tried that could still change
this: a smaller external fraction (diluting less), excluding one source dataset at a time to isolate which
one (if either) is actually hurting, or simply collecting more of our own labeled clips instead of reaching
for external data at all.
