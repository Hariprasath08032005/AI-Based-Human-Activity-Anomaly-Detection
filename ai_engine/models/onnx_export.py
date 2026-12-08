from __future__ import annotations

from pathlib import Path
from typing import Optional

import numpy as np
import torch

from ai_engine.models.autoencoder import ConvAutoencoder


def export_to_onnx(
    model: ConvAutoencoder,
    output_path: str | Path,
    input_size: int = 64,
    in_channels: int = 4,
) -> Path:
    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    model.eval()
    dummy = torch.randn(1, in_channels, input_size, input_size, dtype=torch.float32)
    torch.onnx.export(
        model,
        dummy,
        str(dest),
        export_params=True,
        opset_version=17,
        do_constant_folding=True,
        input_names=["input"],
        output_names=["reconstruction"],
        dynamic_axes={"input": {0: "batch_size"}, "reconstruction": {0: "batch_size"}},
        dynamo=False,
    )
    return dest


class ONNXAutoencoderRunner:
    """ONNX Runtime inference wrapper compatible with future TensorRT execution providers."""

    def __init__(self, onnx_path: str | Path, providers: Optional[list[str]] = None) -> None:
        import onnxruntime as ort

        avail = ort.get_available_providers()
        chosen = providers or [
            p for p in ["CUDAExecutionProvider", "CPUExecutionProvider"] if p in avail
        ]
        self.session = ort.InferenceSession(str(onnx_path), providers=chosen or ["CPUExecutionProvider"])
        self.input_name = self.session.get_inputs()[0].name

    def reconstruct(self, batch_nchw: np.ndarray) -> np.ndarray:
        outputs = self.session.run(None, {self.input_name: batch_nchw.astype(np.float32)})
        return outputs[0]
