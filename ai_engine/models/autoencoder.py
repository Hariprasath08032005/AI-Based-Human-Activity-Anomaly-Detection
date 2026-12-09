from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import torch
import torch.nn as nn


class ConvAutoencoder(nn.Module):
    """Unsupervised Convolutional Autoencoder trained on normal human activity footage.

    Input tensor shape: (B, C, H, W) where H=W=input_size (default 64),
    C=4 (RGB + normalized Farneback optical flow magnitude) or C=3 (RGB).
    """

    def __init__(
        self,
        in_channels: int = 4,
        latent_dim: int = 128,
        input_size: int = 64,
    ) -> None:
        super().__init__()
        self.in_channels = in_channels
        self.latent_dim = latent_dim
        self.input_size = input_size
        spatial_bottleneck = max(2, input_size // 16)
        self._spatial_bottleneck = spatial_bottleneck
        flat_dim = 128 * spatial_bottleneck * spatial_bottleneck

        self.encoder = nn.Sequential(
            nn.Conv2d(in_channels, 32, kernel_size=4, stride=2, padding=1),
            nn.BatchNorm2d(32),
            nn.LeakyReLU(0.2, inplace=True),
            nn.Conv2d(32, 64, kernel_size=4, stride=2, padding=1),
            nn.BatchNorm2d(64),
            nn.LeakyReLU(0.2, inplace=True),
            nn.Conv2d(64, 128, kernel_size=4, stride=2, padding=1),
            nn.BatchNorm2d(128),
            nn.LeakyReLU(0.2, inplace=True),
            nn.Conv2d(128, 128, kernel_size=4, stride=2, padding=1),
            nn.BatchNorm2d(128),
            nn.LeakyReLU(0.2, inplace=True),
        )
        self.fc_enc = nn.Linear(flat_dim, latent_dim)
        self.fc_dec = nn.Linear(latent_dim, flat_dim)
        self.decoder = nn.Sequential(
            nn.ConvTranspose2d(128, 128, kernel_size=4, stride=2, padding=1),
            nn.BatchNorm2d(128),
            nn.ReLU(inplace=True),
            nn.ConvTranspose2d(128, 64, kernel_size=4, stride=2, padding=1),
            nn.BatchNorm2d(64),
            nn.ReLU(inplace=True),
            nn.ConvTranspose2d(64, 32, kernel_size=4, stride=2, padding=1),
            nn.BatchNorm2d(32),
            nn.ReLU(inplace=True),
            nn.ConvTranspose2d(32, in_channels, kernel_size=4, stride=2, padding=1),
            nn.Sigmoid(),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        z_map = self.encoder(x)
        b = z_map.size(0)
        z = self.fc_enc(z_map.view(b, -1))
        dec_in = self.fc_dec(z).view(
            b, 128, self._spatial_bottleneck, self._spatial_bottleneck
        )
        recon = self.decoder(dec_in)
        if recon.shape[-2:] != x.shape[-2:]:
            recon = nn.functional.interpolate(
                recon, size=x.shape[-2:], mode="bilinear", align_corners=False
            )
        return recon


class ConvLSTMCell(nn.Module):
    """Convolutional LSTM cell for spatiotemporal normal-activity modeling."""

    def __init__(self, in_channels: int, hidden_channels: int, kernel_size: int = 3) -> None:
        super().__init__()
        padding = kernel_size // 2
        self.hidden_channels = hidden_channels
        self.conv = nn.Conv2d(
            in_channels + hidden_channels,
            4 * hidden_channels,
            kernel_size=kernel_size,
            padding=padding,
        )

    def forward(
        self, x: torch.Tensor, state: Optional[Tuple[torch.Tensor, torch.Tensor]] = None
    ) -> Tuple[torch.Tensor, torch.Tensor]:
        b, _, h, w = x.shape
        if state is None:
            h_cur = torch.zeros(b, self.hidden_channels, h, w, device=x.device)
            c_cur = torch.zeros(b, self.hidden_channels, h, w, device=x.device)
        else:
            h_cur, c_cur = state
        combined = torch.cat([x, h_cur], dim=1)
        gates = self.conv(combined)
        i, f, o, g = torch.chunk(gates, 4, dim=1)
        i = torch.sigmoid(i)
        f = torch.sigmoid(f)
        o = torch.sigmoid(o)
        g = torch.tanh(g)
        c_next = f * c_cur + i * g
        h_next = o * torch.tanh(c_next)
        return h_next, c_next


class ConvLSTMAutoencoder(nn.Module):
    """Spatiotemporal ConvLSTM Autoencoder / Future-Frame predictor for sequence clips (B, T, C, H, W)."""

    def __init__(self, in_channels: int = 4, hidden_channels: int = 64) -> None:
        super().__init__()
        self.in_channels = in_channels
        self.hidden_channels = hidden_channels
        self.spatial_enc = nn.Sequential(
            nn.Conv2d(in_channels, 32, kernel_size=4, stride=2, padding=1),
            nn.LeakyReLU(0.2, inplace=True),
            nn.Conv2d(32, hidden_channels, kernel_size=4, stride=2, padding=1),
            nn.LeakyReLU(0.2, inplace=True),
        )
        self.conv_lstm = ConvLSTMCell(hidden_channels, hidden_channels)
        self.spatial_dec = nn.Sequential(
            nn.ConvTranspose2d(hidden_channels, 32, kernel_size=4, stride=2, padding=1),
            nn.ReLU(inplace=True),
            nn.ConvTranspose2d(32, in_channels, kernel_size=4, stride=2, padding=1),
            nn.Sigmoid(),
        )

    def forward(self, seq: torch.Tensor) -> torch.Tensor:
        # seq shape: (B, T, C, H, W) -> returns reconstructed sequence (B, T, C, H, W)
        b, t, _, _, _ = seq.shape
        state = None
        outputs = []
        for step in range(t):
            feat = self.spatial_enc(seq[:, step])
            h_next, c_next = self.conv_lstm(feat, state)
            state = (h_next, c_next)
            outputs.append(self.spatial_dec(h_next))
        return torch.stack(outputs, dim=1)


def save_autoencoder_checkpoint(
    model: nn.Module,
    path: str | Path,
    *,
    architecture: str = "conv_autoencoder",
    calibration: Optional[Dict[str, float]] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> Path:
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "architecture": architecture,
        "in_channels": getattr(model, "in_channels", 4),
        "latent_dim": getattr(model, "latent_dim", 128),
        "input_size": getattr(model, "input_size", 64),
        "hidden_channels": getattr(model, "hidden_channels", 64),
        "state_dict": model.state_dict(),
        "calibration": calibration or {
            "error_mean": 0.015,
            "error_std": 0.010,
            "error_p95": 0.035,
            "error_p99": 0.050,
        },
        "metadata": metadata or {},
    }
    torch.save(payload, dest)
    return dest


def load_autoencoder_checkpoint(
    path: str | Path,
    device: str = "cpu",
) -> Tuple[nn.Module, Dict[str, float], Dict[str, Any]]:
    ckpt = torch.load(path, map_location=device, weights_only=True)
    arch = ckpt.get("architecture", "conv_autoencoder")
    in_channels = int(ckpt.get("in_channels", 4))
    if arch == "conv_lstm_autoencoder":
        model: nn.Module = ConvLSTMAutoencoder(
            in_channels=in_channels,
            hidden_channels=int(ckpt.get("hidden_channels", 64)),
        )
    else:
        model = ConvAutoencoder(
            in_channels=in_channels,
            latent_dim=int(ckpt.get("latent_dim", 128)),
            input_size=int(ckpt.get("input_size", 64)),
        )
    model.load_state_dict(ckpt["state_dict"])
    model.to(device)
    model.eval()
    calibration = ckpt.get("calibration", {})
    metadata = ckpt.get("metadata", {})
    return model, calibration, metadata


def load_autoencoder_metadata(
    path: str | Path,
) -> Tuple[Dict[str, float], Dict[str, Any], int]:
    """Load calibration stats, metadata, and input_size from a checkpoint without building weights."""
    ckpt = torch.load(path, map_location="cpu", weights_only=True)
    calibration = ckpt.get("calibration", {}) or {}
    metadata = ckpt.get("metadata", {}) or {}
    input_size = int(ckpt.get("input_size", 64))
    return calibration, metadata, input_size
