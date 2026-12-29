"""HRNet architecture, ported from WASB-SBDT (https://github.com/nttcom/WASB-SBDT,
MIT licensed) so its pretrained small-ball-detection weights can be loaded and
fine-tuned here. Upstream in turn credits HRNet-Image-Classification and Bin
Xiao / Bowen Cheng (Microsoft, MIT licensed) for the base architecture.

WASB_CONFIG below isn't copied from upstream's config file (we don't have
their exact yaml) -- it's reverse-derived from the actual shapes and block
counts found in the downloaded wasb_tennis_best.pth.tar checkpoint itself
(see git history / README for how), which is the more reliable source: it's
guaranteed to match these specific weights. load_pretrained_hrnet() loads with
strict=True specifically so any mismatch between this config and the real
checkpoint fails loudly instead of silently loading wrong/partial weights.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import torch
from torch import nn

BN_MOMENTUM = 0.1

# Reverse-derived from wasb_tennis_best.pth.tar's state_dict (see module
# docstring). Dict-access throughout (the original upstream file inconsistently
# mixed cfg['x'] and cfg.x — this port picks one to avoid that bug).
WASB_CONFIG: dict[str, Any] = {
    "frames_in": 3,
    "frames_out": 3,
    "out_scales": [0],
    "inp_width": 512,
    "inp_height": 288,
    "MODEL": {
        "EXTRA": {
            "STEM": {"STRIDES": [1, 1], "INPLANES": 64},
            "STAGE1": {"NUM_CHANNELS": [32], "BLOCK": "BOTTLENECK", "NUM_BLOCKS": [1]},
            "STAGE2": {
                "NUM_MODULES": 1,
                "NUM_BRANCHES": 2,
                "BLOCK": "BASIC",
                "NUM_BLOCKS": [2, 2],
                "NUM_CHANNELS": [16, 32],
                "FUSE_METHOD": "SUM",
            },
            "STAGE3": {
                "NUM_MODULES": 1,
                "NUM_BRANCHES": 3,
                "BLOCK": "BASIC",
                "NUM_BLOCKS": [2, 2, 2],
                "NUM_CHANNELS": [16, 32, 64],
                "FUSE_METHOD": "SUM",
            },
            "STAGE4": {
                "NUM_MODULES": 1,
                "NUM_BRANCHES": 4,
                "BLOCK": "BASIC",
                "NUM_BLOCKS": [2, 2, 2, 2],
                "NUM_CHANNELS": [16, 32, 64, 128],
                "FUSE_METHOD": "SUM",
            },
            "DECONV": {"NUM_DECONVS": 0, "KERNEL_SIZE": []},
            "FINAL_CONV_KERNEL": 1,
        }
    },
}


def conv3x3(in_planes: int, out_planes: int, stride: int = 1) -> nn.Conv2d:
    return nn.Conv2d(in_planes, out_planes, kernel_size=3, stride=stride, padding=1, bias=False)


class ResidualBlock(nn.Module):
    """Common base for BasicBlock and Bottleneck purely so `block` params
    below can be typed precisely: nn.Module itself has no class-level
    `expansion`, which both subclasses define."""

    expansion: int


class BasicBlock(ResidualBlock):
    expansion = 1

    def __init__(self, inplanes: int, planes: int, stride: int = 1, downsample: nn.Module | None = None) -> None:
        super().__init__()
        self.conv1 = conv3x3(inplanes, planes, stride)
        self.bn1 = nn.BatchNorm2d(planes, momentum=BN_MOMENTUM)
        self.relu = nn.ReLU(inplace=True)
        self.conv2 = conv3x3(planes, planes)
        self.bn2 = nn.BatchNorm2d(planes, momentum=BN_MOMENTUM)
        self.downsample = downsample

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        residual = x
        out = self.relu(self.bn1(self.conv1(x)))
        out = self.bn2(self.conv2(out))
        if self.downsample is not None:
            residual = self.downsample(x)
        return self.relu(out + residual)


class Bottleneck(ResidualBlock):
    expansion = 4

    def __init__(self, inplanes: int, planes: int, stride: int = 1, downsample: nn.Module | None = None) -> None:
        super().__init__()
        self.conv1 = nn.Conv2d(inplanes, planes, kernel_size=1, bias=False)
        self.bn1 = nn.BatchNorm2d(planes, momentum=BN_MOMENTUM)
        self.conv2 = nn.Conv2d(planes, planes, kernel_size=3, stride=stride, padding=1, bias=False)
        self.bn2 = nn.BatchNorm2d(planes, momentum=BN_MOMENTUM)
        self.conv3 = nn.Conv2d(planes, planes * self.expansion, kernel_size=1, bias=False)
        self.bn3 = nn.BatchNorm2d(planes * self.expansion, momentum=BN_MOMENTUM)
        self.relu = nn.ReLU(inplace=True)
        self.downsample = downsample

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        residual = x
        out = self.relu(self.bn1(self.conv1(x)))
        out = self.relu(self.bn2(self.conv2(out)))
        out = self.bn3(self.conv3(out))
        if self.downsample is not None:
            residual = self.downsample(x)
        return self.relu(out + residual)


BLOCKS_BY_NAME: dict[str, type[ResidualBlock]] = {"BASIC": BasicBlock, "BOTTLENECK": Bottleneck}


class HighResolutionModule(nn.Module):
    def __init__(
        self,
        num_branches: int,
        block: type[ResidualBlock],
        num_blocks: list[int],
        num_inchannels: list[int],
        num_channels: list[int],
        multi_scale_output: bool = True,
    ) -> None:
        super().__init__()
        self.num_branches = num_branches
        self.num_inchannels = num_inchannels
        self.multi_scale_output = multi_scale_output
        self.branches = self._make_branches(num_branches, block, num_blocks, num_channels)
        self.fuse_layers = self._make_fuse_layers()
        self.relu = nn.ReLU(True)

    def _make_one_branch(self, branch_index: int, block: type[ResidualBlock], num_blocks: list[int], num_channels: list[int]) -> nn.Sequential:
        downsample = None
        out_channels = num_channels[branch_index] * block.expansion
        if self.num_inchannels[branch_index] != out_channels:
            downsample = nn.Sequential(
                nn.Conv2d(self.num_inchannels[branch_index], out_channels, kernel_size=1, bias=False),
                nn.BatchNorm2d(out_channels, momentum=BN_MOMENTUM),
            )
        layers = [block(self.num_inchannels[branch_index], num_channels[branch_index], 1, downsample)]
        self.num_inchannels[branch_index] = out_channels
        for _ in range(1, num_blocks[branch_index]):
            layers.append(block(self.num_inchannels[branch_index], num_channels[branch_index]))
        return nn.Sequential(*layers)

    def _make_branches(self, num_branches: int, block: type[ResidualBlock], num_blocks: list[int], num_channels: list[int]) -> nn.ModuleList:
        return nn.ModuleList(
            [self._make_one_branch(i, block, num_blocks, num_channels) for i in range(num_branches)]
        )

    def _make_fuse_layers(self) -> nn.ModuleList | None:
        if self.num_branches == 1:
            return None
        num_inchannels = self.num_inchannels
        fuse_layers = []
        for i in range(self.num_branches if self.multi_scale_output else 1):
            fuse_layer: list[nn.Module | None] = []
            for j in range(self.num_branches):
                if j > i:
                    fuse_layer.append(
                        nn.Sequential(
                            nn.Conv2d(num_inchannels[j], num_inchannels[i], 1, 1, 0, bias=False),
                            nn.BatchNorm2d(num_inchannels[i]),
                            nn.Upsample(scale_factor=2 ** (j - i), mode="nearest"),
                        )
                    )
                elif j == i:
                    fuse_layer.append(None)
                else:
                    conv3x3s = []
                    for k in range(i - j):
                        if k == i - j - 1:
                            conv3x3s.append(
                                nn.Sequential(
                                    nn.Conv2d(num_inchannels[j], num_inchannels[i], 3, 2, 1, bias=False),
                                    nn.BatchNorm2d(num_inchannels[i]),
                                )
                            )
                        else:
                            conv3x3s.append(
                                nn.Sequential(
                                    nn.Conv2d(num_inchannels[j], num_inchannels[j], 3, 2, 1, bias=False),
                                    nn.BatchNorm2d(num_inchannels[j]),
                                    nn.ReLU(True),
                                )
                            )
                    fuse_layer.append(nn.Sequential(*conv3x3s))
            # ModuleList does accept None entries at runtime (add_module
            # explicitly allows it, as an empty slot) -- the stub just
            # doesn't know that.
            fuse_layers.append(nn.ModuleList(fuse_layer))  # type: ignore[arg-type]
        return nn.ModuleList(fuse_layers)

    def get_num_inchannels(self) -> list[int]:
        return self.num_inchannels

    def forward(self, x: list[torch.Tensor]) -> list[torch.Tensor]:
        if self.num_branches == 1:
            return [self.branches[0](x[0])]
        for i in range(self.num_branches):
            x[i] = self.branches[i](x[i])
        assert self.fuse_layers is not None
        x_fuse = []
        for i in range(len(self.fuse_layers)):
            # self.fuse_layers is a ModuleList of ModuleLists; the stubs only
            # know ModuleList.__getitem__ returns a plain Module, not that
            # nested element is itself indexable.
            y = x[0] if i == 0 else self.fuse_layers[i][0](x[0])  # type: ignore[index]
            for j in range(1, self.num_branches):
                y = y + x[j] if i == j else y + self.fuse_layers[i][j](x[j])  # type: ignore[index]
            x_fuse.append(self.relu(y))
        return x_fuse


class HRNet(nn.Module):
    """Takes `frames_in` stacked RGB frames (3*frames_in channels) and
    outputs a dict with one entry per entry in cfg['out_scales'], each a
    (batch, frames_out, H, W) heatmap tensor — one heatmap per input frame."""

    def __init__(self, cfg: dict[str, Any] = WASB_CONFIG) -> None:
        super().__init__()
        self._frames_out = cfg["frames_out"]
        self._out_scales = cfg["out_scales"]
        extra = cfg["MODEL"]["EXTRA"]
        stem_strides = extra["STEM"]["STRIDES"]
        stem_inplanes = extra["STEM"]["INPLANES"]

        self.conv1 = nn.Conv2d(3 * cfg["frames_in"], stem_inplanes, 3, stem_strides[0], 1, bias=False)
        self.bn1 = nn.BatchNorm2d(stem_inplanes, momentum=BN_MOMENTUM)
        self.conv2 = nn.Conv2d(stem_inplanes, stem_inplanes, 3, stem_strides[1], 1, bias=False)
        self.bn2 = nn.BatchNorm2d(stem_inplanes, momentum=BN_MOMENTUM)
        self.relu = nn.ReLU(inplace=True)

        stage1_cfg = extra["STAGE1"]
        block = BLOCKS_BY_NAME[stage1_cfg["BLOCK"]]
        self.layer1 = self._make_layer(block, stem_inplanes, stage1_cfg["NUM_CHANNELS"][0], stage1_cfg["NUM_BLOCKS"][0])
        stage1_out_channels = block.expansion * stage1_cfg["NUM_CHANNELS"][0]

        self.stage2_cfg = extra["STAGE2"]
        pre_stage_channels = [stage1_out_channels]
        self.transition1, self.stage2, pre_stage_channels = self._build_stage(self.stage2_cfg, pre_stage_channels)

        self.stage3_cfg = extra["STAGE3"]
        self.transition2, self.stage3, pre_stage_channels = self._build_stage(self.stage3_cfg, pre_stage_channels)

        self.stage4_cfg = extra["STAGE4"]
        self.transition3, self.stage4, pre_stage_channels = self._build_stage(self.stage4_cfg, pre_stage_channels)

        self.num_deconvs = extra["DECONV"]["NUM_DECONVS"]
        self.deconv_layers = nn.ModuleList()  # NUM_DECONVS is 0 for this checkpoint
        kernel_size = extra["FINAL_CONV_KERNEL"]
        self.final_layers = nn.ModuleList(
            [nn.Conv2d(pre_stage_channels[scale], self._frames_out, kernel_size) for scale in self._out_scales]
        )

    def _build_stage(self, stage_cfg: dict[str, Any], pre_stage_channels: list[int]) -> tuple[nn.ModuleList, nn.Sequential, list[int]]:
        block = BLOCKS_BY_NAME[stage_cfg["BLOCK"]]
        num_channels = [c * block.expansion for c in stage_cfg["NUM_CHANNELS"]]
        transition = self._make_transition_layer(pre_stage_channels, num_channels)
        stage, out_channels = self._make_stage(stage_cfg, num_channels)
        return transition, stage, out_channels

    def _make_transition_layer(self, pre_channels: list[int], cur_channels: list[int]) -> nn.ModuleList:
        num_branches_cur = len(cur_channels)
        num_branches_pre = len(pre_channels)
        transition_layers: list[nn.Module | None] = []
        for i in range(num_branches_cur):
            if i < num_branches_pre:
                if cur_channels[i] != pre_channels[i]:
                    transition_layers.append(
                        nn.Sequential(
                            nn.Conv2d(pre_channels[i], cur_channels[i], 3, 1, 1, bias=False),
                            nn.BatchNorm2d(cur_channels[i], momentum=BN_MOMENTUM),
                            nn.ReLU(inplace=True),
                        )
                    )
                else:
                    transition_layers.append(None)
            else:
                conv3x3s = []
                for j in range(i + 1 - num_branches_pre):
                    in_ch = pre_channels[-1]
                    out_ch = cur_channels[i] if j == i - num_branches_pre else in_ch
                    conv3x3s.append(
                        nn.Sequential(
                            nn.Conv2d(in_ch, out_ch, 3, 2, 1, bias=False),
                            nn.BatchNorm2d(out_ch, momentum=BN_MOMENTUM),
                            nn.ReLU(inplace=True),
                        )
                    )
                transition_layers.append(nn.Sequential(*conv3x3s))
        return nn.ModuleList(transition_layers)  # type: ignore[arg-type]

    def _make_layer(self, block: type[ResidualBlock], inplanes: int, planes: int, blocks: int, stride: int = 1) -> nn.Sequential:
        downsample = None
        out_channels = planes * block.expansion
        if stride != 1 or inplanes != out_channels:
            downsample = nn.Sequential(
                nn.Conv2d(inplanes, out_channels, kernel_size=1, stride=stride, bias=False),
                nn.BatchNorm2d(out_channels, momentum=BN_MOMENTUM),
            )
        layers = [block(inplanes, planes, stride, downsample)]
        for _ in range(1, blocks):
            layers.append(block(out_channels, planes))
        return nn.Sequential(*layers)

    def _make_stage(self, layer_config: dict[str, Any], num_inchannels: list[int]) -> tuple[nn.Sequential, list[int]]:
        block = BLOCKS_BY_NAME[layer_config["BLOCK"]]
        modules = []
        for _ in range(layer_config["NUM_MODULES"]):
            module = HighResolutionModule(
                layer_config["NUM_BRANCHES"], block, layer_config["NUM_BLOCKS"], num_inchannels, layer_config["NUM_CHANNELS"]
            )
            modules.append(module)
            num_inchannels = module.get_num_inchannels()
        return nn.Sequential(*modules), num_inchannels

    def forward(self, x: torch.Tensor) -> dict[int, torch.Tensor]:
        x = self.relu(self.bn1(self.conv1(x)))
        x = self.relu(self.bn2(self.conv2(x)))
        x = self.layer1(x)

        x_list = [self.transition1[i](x) if self.transition1[i] is not None else x for i in range(self.stage2_cfg["NUM_BRANCHES"])]
        y_list = self.stage2(x_list)

        x_list = [
            self.transition2[i](y_list[-1]) if self.transition2[i] is not None else y_list[i]
            for i in range(self.stage3_cfg["NUM_BRANCHES"])
        ]
        y_list = self.stage3(x_list)

        x_list = [
            self.transition3[i](y_list[-1]) if self.transition3[i] is not None else y_list[i]
            for i in range(self.stage4_cfg["NUM_BRANCHES"])
        ]
        y_list = self.stage4(x_list)

        return {scale: self.final_layers[idx](y_list[scale]) for idx, scale in enumerate(self._out_scales)}


def load_pretrained_hrnet(checkpoint_path: str | Path, cfg: dict[str, Any] = WASB_CONFIG) -> HRNet:
    """Builds HRNet(cfg) and loads a checkpoint into it with strict=True, so
    any architecture/weights mismatch raises immediately instead of
    silently loading a partial/wrong model. Accepts both the upstream
    WASB-SBDT checkpoint format (a dict with a "model_state_dict" key) and
    our own fine-tuned checkpoints from train_wasb.py (a bare state dict,
    same convention train.py uses for BallCenterNet)."""
    model = HRNet(cfg)
    checkpoint = torch.load(str(checkpoint_path), map_location="cpu", weights_only=True)
    state_dict = checkpoint.get("model_state_dict", checkpoint)
    model.load_state_dict(state_dict, strict=True)
    model.eval()
    return model
