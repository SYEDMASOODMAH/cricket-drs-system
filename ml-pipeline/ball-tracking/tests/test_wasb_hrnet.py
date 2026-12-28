from __future__ import annotations

import torch
from ball_tracking.wasb_hrnet import WASB_CONFIG, HRNet


def test_forward_pass_produces_expected_heatmap_shape() -> None:
    model = HRNet(WASB_CONFIG)
    model.eval()

    batch = torch.rand(2, 3 * WASB_CONFIG["frames_in"], WASB_CONFIG["inp_height"], WASB_CONFIG["inp_width"])
    with torch.no_grad():
        output = model(batch)

    assert set(output.keys()) == set(WASB_CONFIG["out_scales"])
    heatmap = output[0]
    assert heatmap.shape == (2, WASB_CONFIG["frames_out"], WASB_CONFIG["inp_height"], WASB_CONFIG["inp_width"])
