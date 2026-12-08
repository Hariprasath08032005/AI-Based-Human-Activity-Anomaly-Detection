from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

from ai_engine.tracker import TrackedPerson


@dataclass
class PersonFeatures:
    track_id: int
    bbox: List[float]
    confidence: float
    center: Tuple[float, float]
    size: Tuple[float, float]
    speed_px_per_sec: float
    acceleration_px_per_sec2: float
    flow_magnitude_mean: float
    flow_magnitude_max: float


@dataclass
class FrameFeatures:
    frame_index: int
    timestamp_sec: float
    global_flow_mean: float
    global_flow_max: float
    flow_magnitude_map: np.ndarray
    person_features: List[PersonFeatures]
    model_input_tensor: np.ndarray  # shape: (C, H, W), float32 in [0, 1]


class FeatureExtractor:
    """Extracts kinematic, Farneback optical-flow, and normalized frame+flow tensors."""

    def __init__(self, input_size: int = 64, include_flow_channel: bool = True) -> None:
        self.input_size = input_size
        self.include_flow_channel = include_flow_channel
        self._prev_gray: Optional[np.ndarray] = None
        self._prev_kinematics: Dict[int, Tuple[float, float, float, float]] = {}

    def reset(self) -> None:
        self._prev_gray = None
        self._prev_kinematics.clear()

    def extract(
        self,
        frame_bgr: np.ndarray,
        tracked_people: List[TrackedPerson],
        frame_index: int,
        timestamp_sec: float,
    ) -> FrameFeatures:
        h, w = frame_bgr.shape[:2]
        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)

        if self._prev_gray is not None and self._prev_gray.shape == gray.shape:
            flow = cv2.calcOpticalFlowFarneback(
                self._prev_gray,
                gray,
                None,
                pyr_scale=0.5,
                levels=3,
                winsize=15,
                iterations=3,
                poly_n=5,
                poly_sigma=1.2,
                flags=0,
            )
            mag, _ = cv2.cartToPolar(flow[..., 0], flow[..., 1])
        else:
            mag = np.zeros((h, w), dtype=np.float32)

        self._prev_gray = gray
        global_flow_mean = float(np.mean(mag))
        global_flow_max = float(np.max(mag))

        person_features: List[PersonFeatures] = []
        for person in tracked_people:
            x1, y1, x2, y2 = person.bbox
            cx = 0.5 * (x1 + x2)
            cy = 0.5 * (y1 + y2)
            bw = max(1.0, x2 - x1)
            bh = max(1.0, y2 - y1)

            speed = 0.0
            accel = 0.0
            prev = self._prev_kinematics.get(person.track_id)
            if prev is not None:
                px, py, prev_speed, prev_ts = prev
                dt = max(1e-3, timestamp_sec - prev_ts)
                dist = float(np.hypot(cx - px, cy - py))
                speed = dist / dt
                accel = (speed - prev_speed) / dt
            self._prev_kinematics[person.track_id] = (cx, cy, speed, timestamp_sec)

            ix1 = max(0, min(w - 1, int(x1)))
            iy1 = max(0, min(h - 1, int(y1)))
            ix2 = max(ix1 + 1, min(w, int(x2)))
            iy2 = max(iy1 + 1, min(h, int(y2)))
            roi_mag = mag[iy1:iy2, ix1:ix2]
            roi_mean = float(np.mean(roi_mag)) if roi_mag.size > 0 else 0.0
            roi_max = float(np.max(roi_mag)) if roi_mag.size > 0 else 0.0

            person_features.append(
                PersonFeatures(
                    track_id=person.track_id,
                    bbox=list(person.bbox),
                    confidence=person.confidence,
                    center=(round(cx, 2), round(cy, 2)),
                    size=(round(bw, 2), round(bh, 2)),
                    speed_px_per_sec=round(speed, 2),
                    acceleration_px_per_sec2=round(accel, 2),
                    flow_magnitude_mean=round(roi_mean, 4),
                    flow_magnitude_max=round(roi_max, 4),
                )
            )

        # Build normalized model tensor (C, H, W)
        rgb_resized = cv2.resize(
            cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB),
            (self.input_size, self.input_size),
            interpolation=cv2.INTER_AREA,
        )
        rgb_norm = rgb_resized.astype(np.float32) / 255.0
        rgb_chw = np.transpose(rgb_norm, (2, 0, 1))

        if self.include_flow_channel:
            flow_resized = cv2.resize(
                mag, (self.input_size, self.input_size), interpolation=cv2.INTER_AREA
            )
            # Soft-clip flow magnitude at 15 px/frame so normal walking & running remain distinguishable
            flow_norm = np.clip(flow_resized / 15.0, 0.0, 1.0).astype(np.float32)[None, ...]
            tensor = np.concatenate([rgb_chw, flow_norm], axis=0)
        else:
            tensor = rgb_chw

        return FrameFeatures(
            frame_index=frame_index,
            timestamp_sec=timestamp_sec,
            global_flow_mean=round(global_flow_mean, 4),
            global_flow_max=round(global_flow_max, 4),
            flow_magnitude_map=mag,
            person_features=person_features,
            model_input_tensor=tensor,
        )
