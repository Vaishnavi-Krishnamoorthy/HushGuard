"""Dual-branch 2D Residual CNN operating on Log-Mel spectrograms and MFCC+Delta stacks."""

from __future__ import annotations

import torch
import torch.nn as nn


class ResidualConvBlock(nn.Module):
    """2D residual block with BatchNorm and SiLU activation (ONNX-friendly)."""

    def __init__(self, in_ch: int, out_ch: int, dropout: float = 0.0) -> None:
        super().__init__()
        self.conv1 = nn.Conv2d(in_ch, out_ch, kernel_size=3, padding=1, bias=False)
        self.bn1 = nn.BatchNorm2d(out_ch)
        self.act = nn.SiLU(inplace=True)
        self.drop = nn.Dropout2d(dropout) if dropout > 0 else nn.Identity()
        self.conv2 = nn.Conv2d(out_ch, out_ch, kernel_size=3, padding=1, bias=False)
        self.bn2 = nn.BatchNorm2d(out_ch)
        self.shortcut = (
            nn.Sequential(
                nn.Conv2d(in_ch, out_ch, kernel_size=1, bias=False),
                nn.BatchNorm2d(out_ch),
            )
            if in_ch != out_ch
            else nn.Identity()
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        residual = self.shortcut(x)
        out = self.act(self.bn1(self.conv1(x)))
        out = self.drop(out)
        out = self.bn2(self.conv2(out))
        return self.act(out + residual)


def _global_avg_max_pool(x: torch.Tensor) -> torch.Tensor:
    avg_p = torch.mean(x, dim=(2, 3))
    max_p = torch.amax(x, dim=(2, 3))
    return torch.cat([avg_p, max_p], dim=1)


class AcousticDistressCNN(nn.Module):
    """Dual-branch CNN fusing Log-Mel Spectrogram and MFCC+Delta+Delta2 representations."""

    def __init__(self, num_classes: int = 13, dropout: float = 0.35) -> None:
        super().__init__()
        self.num_classes = num_classes

        self.mel_branch = nn.Sequential(
            nn.Conv2d(1, 32, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm2d(32),
            nn.SiLU(inplace=True),
            nn.MaxPool2d(kernel_size=2),
            ResidualConvBlock(32, 64, dropout=0.05),
            nn.MaxPool2d(kernel_size=2),
            ResidualConvBlock(64, 128, dropout=0.10),
            nn.MaxPool2d(kernel_size=2),
            ResidualConvBlock(128, 192, dropout=0.10),
        )

        self.mfcc_branch = nn.Sequential(
            nn.Conv2d(3, 32, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm2d(32),
            nn.SiLU(inplace=True),
            nn.MaxPool2d(kernel_size=2),
            ResidualConvBlock(32, 64, dropout=0.05),
            nn.MaxPool2d(kernel_size=2),
            ResidualConvBlock(64, 128, dropout=0.10),
            nn.MaxPool2d(kernel_size=2),
        )

        # Mel outputs 192*2=384, MFCC outputs 128*2=256 -> 640 total
        self.classifier = nn.Sequential(
            nn.LayerNorm(640),
            nn.Dropout(dropout),
            nn.Linear(640, 256),
            nn.SiLU(inplace=True),
            nn.Dropout(dropout * 0.7),
            nn.Linear(256, num_classes),
        )

    def forward(self, mel_spec: torch.Tensor, mfcc: torch.Tensor) -> torch.Tensor:
        mel_feat = _global_avg_max_pool(self.mel_branch(mel_spec))
        mfcc_feat = _global_avg_max_pool(self.mfcc_branch(mfcc))
        fused = torch.cat([mel_feat, mfcc_feat], dim=1)
        return self.classifier(fused)
