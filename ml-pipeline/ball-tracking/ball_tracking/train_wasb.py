"""Fine-tunes the pretrained WASB HRNet (wasb_hrnet.py) on our own labeled
cricket frames -- the follow-up to the zero-shot feasibility check in
README.md's "Pretrained-weights experiment" section. Starting from the
tennis-pretrained checkpoint (not random init) is the whole point: it's
already a working "find a small round thing" prior, we're just correcting
its domain-specific false positives (net fabric, etc.) on real data. Run:

    python -m ball_tracking.train_wasb --checkpoint <path to wasb_tennis_best.pth.tar>
"""

from __future__ import annotations

import argparse
from pathlib import Path

import torch
from torch.utils.data import DataLoader

from ball_tracking.dataset import load_samples, split_by_clip
from ball_tracking.external_heatmap_dataset import build_external_triplets
from ball_tracking.wasb_affine import get_frame_transform
from ball_tracking.wasb_heatmap_dataset import (
    OUTPUT_SIZE,
    TripletSample,
    WasbHeatmapDataset,
    build_triplet_samples,
    read_frame_dimensions,
)
from ball_tracking.wasb_hrnet import HRNet, load_pretrained_hrnet
from ball_tracking.wasb_infer import decode_heatmap_peak

CHECKPOINT_PATH = "wasb_finetuned.pt"


def mean_pixel_error(model: HRNet, triplets: list[TripletSample], loader: DataLoader[tuple[torch.Tensor, torch.Tensor]]) -> float:
    """Mean Euclidean distance, in original-frame pixels, between the
    decoded heatmap peak and the label on held-out clips -- same metric
    train.py uses for BallCenterNet, so the two are directly comparable."""
    model.eval()
    total_error = 0.0
    count = 0
    with torch.no_grad():
        offset = 0
        for inputs, _ in loader:
            heatmaps = torch.sigmoid(model(inputs)[0])[:, 1].numpy()
            batch_triplets = triplets[offset : offset + len(inputs)]
            offset += len(inputs)
            for heatmap, triplet in zip(heatmaps, batch_triplets, strict=True):
                height, width = read_frame_dimensions(triplet.frame_paths[1])
                inverse_transform = get_frame_transform(height, width, OUTPUT_SIZE, inv=True)
                peak = decode_heatmap_peak(heatmap, inverse_transform, score_threshold=0.0)
                assert peak is not None  # threshold 0.0 always finds some argmax
                error = ((peak[0] - triplet.center_x) ** 2 + (peak[1] - triplet.center_y) ** 2) ** 0.5
                total_error += error
                count += 1
    return total_error / count if count else float("nan")


def train(
    checkpoint_path: Path,
    epochs: int = 5,
    batch_size: int = 4,
    lr: float = 1e-5,
    output_path: str = CHECKPOINT_PATH,
    external_dirs: list[Path] | None = None,
    external_limit: int | None = None,
) -> float:
    samples = load_samples()
    if not samples:
        raise RuntimeError("no labeled samples found under dataset/labels -- run the labeling tool first")

    # Held-out accuracy must stay measured on our own labeled clips only --
    # external_dirs (filter_external_dataset.py's output) are mixed into the
    # TRAIN split only, after this split is fixed.
    train_samples, val_samples = split_by_clip(samples)
    train_triplets = build_triplet_samples(train_samples)
    val_triplets = build_triplet_samples(val_samples)
    print(
        f"{len(samples)} labeled frames across {len({s.clip_stem for s in samples})} clips "
        f"-> {len(train_triplets)} train / {len(val_triplets)} val triplets "
        f"(some labels dropped where a neighbor frame wasn't cached)"
    )

    if external_dirs:
        external_triplets = build_external_triplets(external_dirs, max_samples=external_limit)
        print(f"+ {len(external_triplets)} external triplets from {[str(d) for d in external_dirs]} (train only)")
        train_triplets = train_triplets + external_triplets

    train_loader: DataLoader[tuple[torch.Tensor, torch.Tensor]] = DataLoader(WasbHeatmapDataset(train_triplets), batch_size=batch_size, shuffle=True)
    val_loader: DataLoader[tuple[torch.Tensor, torch.Tensor]] = DataLoader(WasbHeatmapDataset(val_triplets), batch_size=batch_size, shuffle=False)

    model = load_pretrained_hrnet(checkpoint_path)
    optimizer = torch.optim.Adam(model.parameters(), lr=lr)
    loss_fn = torch.nn.BCEWithLogitsLoss()

    # Same best-epoch-not-last-epoch discipline as train.py: on this little
    # data we expect overfitting well before `epochs` runs out.
    best_val_error = float("inf")
    best_state = None

    for epoch in range(epochs):
        model.train()
        total_loss = 0.0
        for inputs, targets in train_loader:
            optimizer.zero_grad()
            outputs = model(inputs)[0][:, 1]  # middle of 3 frames, out_scales[0]
            loss = loss_fn(outputs, targets)
            loss.backward()
            optimizer.step()
            total_loss += loss.item() * len(inputs)
        avg_loss = total_loss / len(train_triplets)

        val_error = mean_pixel_error(model, val_triplets, val_loader)
        if val_error < best_val_error:
            best_val_error = val_error
            best_state = {k: v.clone() for k, v in model.state_dict().items()}
        print(f"epoch {epoch:3d}  train_bce={avg_loss:.5f}  val_pixel_error={val_error:.1f}px")

    assert best_state is not None
    torch.save(best_state, output_path)
    print(f"saved best checkpoint to {output_path}")
    print(f"best held-out mean pixel error: {best_val_error:.1f}px (on original-frame pixels)")
    return best_val_error


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, required=True, help="path to wasb_tennis_best.pth.tar")
    parser.add_argument("--epochs", type=int, default=5)
    parser.add_argument("--batch-size", type=int, default=4)
    parser.add_argument("--lr", type=float, default=1e-5)
    parser.add_argument("--output", type=str, default=CHECKPOINT_PATH)
    parser.add_argument(
        "--external-dir",
        type=Path,
        action="append",
        dest="external_dirs",
        help="a filter_external_dataset.py output dir (images/ + labels/); repeatable, train-only",
    )
    parser.add_argument("--external-limit", type=int, default=None, help="randomly cap total external triplets to this many")
    args = parser.parse_args()
    train(args.checkpoint, args.epochs, args.batch_size, args.lr, args.output, args.external_dirs, args.external_limit)
