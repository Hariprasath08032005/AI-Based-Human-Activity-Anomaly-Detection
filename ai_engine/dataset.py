from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Tuple

import cv2
import numpy as np
import torch
from torch.utils.data import Dataset

from ai_engine.features import FeatureExtractor


class NormalVideoFrameDataset(Dataset):
    """PyTorch Dataset loading normal activity video frames + Farneback flow tensors.

    Supports:
    - Directory of MP4/AVI normal training videos
    - Directory of image frames (e.g., UCSD Ped1/Ped2, CUHK Avenue, ShanghaiTech)
    """

    def __init__(
        self,
        source_paths: List[Path],
        input_size: int = 64,
        include_flow_channel: bool = True,
        sample_every_n: int = 2,
        max_frames_per_video: int = 600,
    ) -> None:
        self.input_size = input_size
        self.include_flow_channel = include_flow_channel
        self.tensors: List[np.ndarray] = []

        extractor = FeatureExtractor(
            input_size=input_size, include_flow_channel=include_flow_channel
        )
        for path in source_paths:
            if path.is_dir():
                image_files = sorted(
                    [
                        p
                        for p in path.rglob("*")
                        if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".tif", ".bmp"}
                    ]
                )
                extractor.reset()
                for idx, img_path in enumerate(image_files[:max_frames_per_video]):
                    if idx % sample_every_n != 0:
                        continue
                    frame = cv2.imread(str(img_path))
                    if frame is None:
                        continue
                    ff = extractor.extract(frame, [], idx, idx / 10.0)
                    self.tensors.append(ff.model_input_tensor)
            elif path.is_file() and path.suffix.lower() in {".mp4", ".avi", ".mov", ".mkv"}:
                cap = cv2.VideoCapture(str(path))
                if not cap.isOpened():
                    continue
                fps = cap.get(cv2.CAP_PROP_FPS) or 15.0
                extractor.reset()
                idx = 0
                kept = 0
                while kept < max_frames_per_video:
                    ok, frame = cap.read()
                    if not ok:
                        break
                    if idx % sample_every_n == 0:
                        ff = extractor.extract(frame, [], idx, idx / fps)
                        self.tensors.append(ff.model_input_tensor)
                        kept += 1
                    idx += 1
                cap.release()

    def __len__(self) -> int:
        return len(self.tensors)

    def __getitem__(self, idx: int) -> torch.Tensor:
        return torch.from_numpy(self.tensors[idx]).float()


def split_train_val_tensors(
    dataset: NormalVideoFrameDataset, val_ratio: float = 0.15
) -> Tuple[List[np.ndarray], List[np.ndarray]]:
    n = len(dataset.tensors)
    if n < 4:
        return dataset.tensors, dataset.tensors
    split_idx = max(1, int(n * (1.0 - val_ratio)))
    return dataset.tensors[:split_idx], dataset.tensors[split_idx:]


def load_benchmark_ground_truth(gt_path: Path) -> np.ndarray:
    """Load frame-level binary anomaly labels from JSON, .npy, or .mat (UCSD/Avenue)."""
    suffix = gt_path.suffix.lower()
    if suffix == ".json":
        import json

        data = json.loads(gt_path.read_text(encoding="utf-8"))
        return np.asarray(data["frame_labels"], dtype=np.int32)
    if suffix == ".npy":
        arr = np.load(gt_path)
        return (arr > 0).astype(np.int32).ravel()
    if suffix == ".mat":
        from scipy.io import loadmat

        mat = loadmat(str(gt_path))
        for key in ("volLabel", "gt", "l", "frame_labels"):
            if key in mat:
                raw = mat[key]
                if raw.dtype == object:
                    # CUHK Avenue volLabel cell array: per-frame pixel masks
                    labels = [int(np.any(cell > 0)) for cell in raw.ravel()]
                    return np.asarray(labels, dtype=np.int32)
                return (np.asarray(raw) > 0).astype(np.int32).ravel()
        raise ValueError(f"Could not locate ground-truth label key in {gt_path}")
    raise ValueError(f"Unsupported ground-truth file format: {suffix}")

