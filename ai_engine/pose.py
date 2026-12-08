from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

import numpy as np


@dataclass
class PoseEstimation:
    keypoints: List[List[float]]  # [[x, y, conf], ...]
    torso_tilt_deg: Optional[float]


class PoseExtractor:
    """Optional pose/skeleton feature extractor via YOLOv8-Pose."""

    def __init__(
        self,
        enabled: bool = False,
        model_path: str = "yolov8n-pose.pt",
        device: str = "auto",
    ) -> None:
        self.enabled = enabled
        self.model_path = model_path
        self.device = device
        self._model = None
        if self.enabled and Path(self.model_path).exists():
            try:
                from ultralytics import YOLO

                self._model = YOLO(self.model_path)
            except Exception:
                self._model = None

    @property
    def is_available(self) -> bool:
        return self._model is not None

    def extract(self, frame_bgr: np.ndarray) -> List[PoseEstimation]:
        if self._model is None:
            return []
        results = self._model.predict(
            source=frame_bgr,
            verbose=False,
            device=None if self.device == "auto" else self.device,
        )
        poses: List[PoseEstimation] = []
        if not results or results[0].keypoints is None:
            return poses
        kpts_data = results[0].keypoints.data.cpu().numpy()
        for person_kpts in kpts_data:
            # COCO keypoints: 5/6 shoulders, 11/12 hips
            tilt_deg: Optional[float] = None
            if len(person_kpts) >= 13:
                shoulder_mid = 0.5 * (person_kpts[5][:2] + person_kpts[6][:2])
                hip_mid = 0.5 * (person_kpts[11][:2] + person_kpts[12][:2])
                dx = float(shoulder_mid[0] - hip_mid[0])
                dy = float(hip_mid[1] - shoulder_mid[1])
                tilt_deg = round(float(np.degrees(np.arctan2(abs(dx), max(1e-3, abs(dy))))), 2)
            poses.append(
                PoseEstimation(
                    keypoints=person_kpts.tolist(),
                    torso_tilt_deg=tilt_deg,
                )
            )
        return poses
