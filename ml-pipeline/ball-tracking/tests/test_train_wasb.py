from __future__ import annotations

import torch
from ball_tracking.wasb_heatmap_dataset import OUTPUT_SIZE, render_gaussian_heatmap
from ball_tracking.wasb_hrnet import WASB_CONFIG, HRNet


def test_training_loop_reduces_heatmap_loss_on_a_fixed_batch() -> None:
    """Sanity check for train_wasb.py's loss/optimizer mechanics, using a
    freshly-initialized (not pretrained) small HRNet -- doesn't need the
    external checkpoint file. Not a claim about real accuracy, which
    train_wasb.py's held-out mean_pixel_error covers.

    Uses a rendered Gaussian heatmap (the real target shape train_wasb.py
    trains against), not independent random noise per pixel -- noise has no
    structure to fit and barely converges even after many iterations, which
    would make this both a weaker sanity check and far slower on CPU (a
    full-size HRNet forward+backward is expensive; this keeps batch size
    and iteration count down to what a smooth, learnable target needs)."""
    torch.manual_seed(0)
    model = HRNet(WASB_CONFIG)
    inputs = torch.rand(1, 3 * WASB_CONFIG["frames_in"], WASB_CONFIG["inp_height"], WASB_CONFIG["inp_width"])
    target_heatmap = render_gaussian_heatmap((OUTPUT_SIZE[0] / 2, OUTPUT_SIZE[1] / 2), OUTPUT_SIZE)
    targets = torch.from_numpy(target_heatmap).unsqueeze(0)
    optimizer = torch.optim.Adam(model.parameters(), lr=1e-3)
    loss_fn = torch.nn.BCEWithLogitsLoss()

    def current_loss() -> float:
        return loss_fn(model(inputs)[0][:, 1], targets).item()

    initial_loss = current_loss()
    for _ in range(60):
        optimizer.zero_grad()
        loss = loss_fn(model(inputs)[0][:, 1], targets)
        loss.backward()
        optimizer.step()
    final_loss = current_loss()

    assert final_loss < initial_loss * 0.5
