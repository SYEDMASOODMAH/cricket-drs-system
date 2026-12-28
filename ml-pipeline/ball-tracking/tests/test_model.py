from __future__ import annotations

import torch
from ball_tracking.model import INPUT_HEIGHT, INPUT_WIDTH, BallCenterNet


def test_forward_pass_shape_and_range() -> None:
    model = BallCenterNet()
    batch = torch.rand(4, 3, INPUT_HEIGHT, INPUT_WIDTH)

    output = model(batch)

    assert output.shape == (4, 2)
    assert torch.all(output >= 0.0)
    assert torch.all(output <= 1.0)


def test_training_loop_reduces_loss_on_a_fixed_batch() -> None:
    """Sanity check for the training mechanics (data flows, gradients
    update the weights, loss actually goes down) — not a claim about
    real-world accuracy, which the held-out eval in train.py covers."""
    torch.manual_seed(0)
    model = BallCenterNet()
    images = torch.rand(8, 3, INPUT_HEIGHT, INPUT_WIDTH)
    targets = torch.rand(8, 2)
    optimizer = torch.optim.Adam(model.parameters(), lr=1e-2)
    loss_fn = torch.nn.MSELoss()

    initial_loss = loss_fn(model(images), targets).item()
    for _ in range(300):
        optimizer.zero_grad()
        loss = loss_fn(model(images), targets)
        loss.backward()
        optimizer.step()
    final_loss = loss_fn(model(images), targets).item()

    assert final_loss < initial_loss * 0.5
