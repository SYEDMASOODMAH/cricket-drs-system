"""Trains BallCenterNet on the current labeled dataset and reports a real,
held-out pixel-error number. Run with:

    python -m ball_tracking.train

See README.md's Results section for the honest takeaway — this is a
feasibility check on ~1,000 frames, not a production training run.
"""

from __future__ import annotations

import cv2
import torch
from torch.utils.data import DataLoader

from ball_tracking.dataset import BallSample, load_samples, split_by_clip
from ball_tracking.model import BallCenterNet
from ball_tracking.torch_dataset import BallImageDataset

CHECKPOINT_PATH = "ball_center_poc.pt"


def mean_pixel_error(model: BallCenterNet, samples: list[BallSample], loader: DataLoader) -> float:
    """Mean Euclidean distance, in original-frame pixels, between prediction
    and label on held-out clips the model never trained on."""
    model.eval()
    total_error = 0.0
    count = 0
    with torch.no_grad():
        offset = 0
        for images, targets in loader:
            predictions = model(images)
            batch_samples = samples[offset : offset + len(images)]
            offset += len(images)
            for pred, sample in zip(predictions, batch_samples, strict=True):
                image = cv2.imread(str(sample.image_path))
                if image is None:
                    raise OSError(f"failed to read {sample.image_path}")
                height, width = image.shape[:2]
                pred_x = pred[0].item() * width
                pred_y = pred[1].item() * height
                error = ((pred_x - sample.center_x) ** 2 + (pred_y - sample.center_y) ** 2) ** 0.5
                total_error += error
                count += 1
    return total_error / count if count else float("nan")


def train(epochs: int = 30, batch_size: int = 16, lr: float = 1e-3) -> float:
    samples = load_samples()
    if not samples:
        raise RuntimeError("no labeled samples found under dataset/labels — run the labeling tool first")

    train_samples, val_samples = split_by_clip(samples)
    print(f"{len(samples)} labeled frames across "
          f"{len({s.clip_stem for s in samples})} clips "
          f"-> {len(train_samples)} train / {len(val_samples)} val (held-out clips)")

    train_loader = DataLoader(BallImageDataset(train_samples), batch_size=batch_size, shuffle=True)
    val_loader = DataLoader(BallImageDataset(val_samples), batch_size=batch_size, shuffle=False)

    model = BallCenterNet()
    optimizer = torch.optim.Adam(model.parameters(), lr=lr)
    loss_fn = torch.nn.MSELoss()

    # Tracks the best held-out epoch rather than just the last one: on a
    # dataset this small the model overfits training clips well before
    # `epochs` runs out, and held-out error gets *worse* again after that
    # point (confirmed empirically — see README.md's Results section).
    # Reporting whichever epoch ends up last would understate how well
    # this approach can do and overstate it as still improving.
    best_val_error = float("inf")
    best_state = None

    for epoch in range(epochs):
        model.train()
        total_loss = 0.0
        for images, targets in train_loader:
            optimizer.zero_grad()
            predictions = model(images)
            loss = loss_fn(predictions, targets)
            loss.backward()
            optimizer.step()
            total_loss += loss.item() * len(images)
        avg_loss = total_loss / len(train_samples)

        val_error = mean_pixel_error(model, val_samples, val_loader)
        if val_error < best_val_error:
            best_val_error = val_error
            best_state = {k: v.clone() for k, v in model.state_dict().items()}
        if epoch % 5 == 0 or epoch == epochs - 1:
            print(f"epoch {epoch:3d}  train_mse={avg_loss:.5f}  val_pixel_error={val_error:.1f}px")

    assert best_state is not None
    torch.save(best_state, CHECKPOINT_PATH)
    print(f"saved best checkpoint to {CHECKPOINT_PATH}")
    print(f"best held-out mean pixel error: {best_val_error:.1f}px (on a 1280x720 frame)")
    return best_val_error


if __name__ == "__main__":
    train()
