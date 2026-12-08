"""Train the unsupervised PyTorch Convolutional Autoencoder on normal footage only."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, TensorDataset

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ai_engine.dataset import NormalVideoFrameDataset, split_train_val_tensors
from ai_engine.models.autoencoder import ConvAutoencoder, save_autoencoder_checkpoint
from ai_engine.models.onnx_export import export_to_onnx


def train_autoencoder(
    sources: list[Path],
    output_dir: Path,
    *,
    epochs: int = 25,
    batch_size: int = 16,
    lr: float = 1e-3,
    input_size: int = 64,
    latent_dim: int = 128,
) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    device = "cuda" if torch.cuda.is_available() else "cpu"

    dataset = NormalVideoFrameDataset(sources, input_size=input_size, include_flow_channel=True, sample_every_n=1)
    if len(dataset) == 0:
        raise RuntimeError(f"No training frames loaded from sources: {sources}")

    train_list, val_list = split_train_val_tensors(dataset, val_ratio=0.15)
    train_tensor = torch.from_numpy(np.stack(train_list)).float()
    val_tensor = torch.from_numpy(np.stack(val_list)).float()

    train_loader = DataLoader(TensorDataset(train_tensor), batch_size=batch_size, shuffle=True)
    val_loader = DataLoader(TensorDataset(val_tensor), batch_size=batch_size, shuffle=False)

    model = ConvAutoencoder(in_channels=4, latent_dim=latent_dim, input_size=input_size).to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=lr, weight_decay=1e-5)
    criterion = nn.MSELoss()

    train_losses: list[float] = []
    val_losses: list[float] = []
    best_val = float("inf")
    best_state = None

    for epoch in range(1, epochs + 1):
        model.train()
        running = 0.0
        for (batch_x,) in train_loader:
            batch_x = batch_x.to(device)
            optimizer.zero_grad()
            recon = model(batch_x)
            loss = criterion(recon, batch_x)
            loss.backward()
            optimizer.step()
            running += float(loss.item()) * batch_x.size(0)
        tr_loss = running / len(train_tensor)
        train_losses.append(tr_loss)

        model.eval()
        val_running = 0.0
        with torch.no_grad():
            for (batch_x,) in val_loader:
                batch_x = batch_x.to(device)
                recon = model(batch_x)
                val_running += float(criterion(recon, batch_x).item()) * batch_x.size(0)
        vl_loss = val_running / len(val_tensor)
        val_losses.append(vl_loss)

        if vl_loss <= best_val:
            best_val = vl_loss
            best_state = {k: v.cpu().clone() for k, v in model.state_dict().items()}

        if epoch == 1 or epoch % 5 == 0 or epoch == epochs:
            print(f"Epoch {epoch:02d}/{epochs} | train_mse={tr_loss:.6f} | val_mse={vl_loss:.6f}")

    if best_state is not None:
        model.load_state_dict(best_state)

    # Compute calibration distribution on validation normal frames
    model.eval()
    val_errors: list[float] = []
    with torch.no_grad():
        for (batch_x,) in val_loader:
            batch_x = batch_x.to(device)
            recon = model(batch_x)
            per_sample_mse = torch.mean((batch_x - recon) ** 2, dim=(1, 2, 3))
            val_errors.extend(per_sample_mse.cpu().tolist())

    err_arr = np.asarray(val_errors, dtype=np.float32)
    calibration = {
        "error_mean": float(np.mean(err_arr)),
        "error_std": float(np.std(err_arr)),
        "error_p95": float(np.percentile(err_arr, 95)),
        "error_p99": float(np.percentile(err_arr, 99)),
    }

    ckpt_path = output_dir / "conv_autoencoder_baseline.pt"
    save_autoencoder_checkpoint(
        model,
        ckpt_path,
        architecture="conv_autoencoder",
        calibration=calibration,
        metadata={
            "train_frames": len(train_list),
            "val_frames": len(val_list),
            "epochs": epochs,
            "best_val_mse": round(best_val, 6),
        },
    )

    onnx_path = output_dir / "conv_autoencoder_baseline.onnx"
    export_to_onnx(model.cpu(), onnx_path, input_size=input_size, in_channels=4)

    # Save loss visualization PNG
    plot_path = output_dir / "training_loss.png"
    plt.figure(figsize=(8, 4.5))
    plt.plot(range(1, epochs + 1), train_losses, label="Train MSE", linewidth=2)
    plt.plot(range(1, epochs + 1), val_losses, label="Validation MSE", linewidth=2)
    plt.xlabel("Epoch")
    plt.ylabel("Reconstruction MSE Loss")
    plt.title("Unsupervised ConvAutoencoder Training Loss (Normal Footage Only)")
    plt.legend()
    plt.grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig(plot_path, dpi=140)
    plt.close()

    summary = {
        "checkpoint_path": str(ckpt_path),
        "onnx_path": str(onnx_path),
        "loss_plot_path": str(plot_path),
        "train_frames": len(train_list),
        "val_frames": len(val_list),
        "best_val_mse": round(best_val, 6),
        "calibration": calibration,
    }
    (output_dir / "training_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Train baseline ConvAutoencoder on normal video footage.")
    parser.add_argument(
        "--sources",
        nargs="+",
        default=[str(ROOT / "data" / "samples" / "normal_walkway.mp4")],
        help="Paths to normal-only videos or frame directories.",
    )
    parser.add_argument(
        "--output-dir",
        default=str(ROOT / "data" / "storage" / "models"),
        help="Directory to write checkpoints and training plots.",
    )
    parser.add_argument("--epochs", type=int, default=25)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--input-size", type=int, default=64)
    args = parser.parse_args()

    summary = train_autoencoder(
        [Path(s) for s in args.sources],
        Path(args.output_dir),
        epochs=args.epochs,
        batch_size=args.batch_size,
        input_size=args.input_size,
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
