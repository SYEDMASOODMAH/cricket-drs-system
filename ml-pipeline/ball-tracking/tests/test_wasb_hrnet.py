from __future__ import annotations

from pathlib import Path

import torch
from ball_tracking.wasb_hrnet import WASB_CONFIG, HRNet, load_pretrained_hrnet


def test_forward_pass_produces_expected_heatmap_shape() -> None:
    model = HRNet(WASB_CONFIG)
    model.eval()

    batch = torch.rand(2, 3 * WASB_CONFIG["frames_in"], WASB_CONFIG["inp_height"], WASB_CONFIG["inp_width"])
    with torch.no_grad():
        output = model(batch)

    assert set(output.keys()) == set(WASB_CONFIG["out_scales"])
    heatmap = output[0]
    assert heatmap.shape == (2, WASB_CONFIG["frames_out"], WASB_CONFIG["inp_height"], WASB_CONFIG["inp_width"])


def test_load_pretrained_hrnet_accepts_both_checkpoint_shapes(tmp_path: Path) -> None:
    """Upstream WASB-SBDT checkpoints wrap the weights in {"model_state_dict": ...};
    our own train_wasb.py saves a bare state dict (same convention as train.py's
    BallCenterNet checkpoints). Both must load without error."""
    reference = HRNet(WASB_CONFIG)

    wrapped_path = tmp_path / "wrapped.pt"
    torch.save({"model_state_dict": reference.state_dict()}, wrapped_path)
    bare_path = tmp_path / "bare.pt"
    torch.save(reference.state_dict(), bare_path)

    load_pretrained_hrnet(wrapped_path)
    load_pretrained_hrnet(bare_path)
