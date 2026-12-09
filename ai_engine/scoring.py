from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from ai_engine.features import FrameFeatures


@dataclass
class FrameAnomalyResult:
    frame_index: int
    timestamp_sec: float
    raw_mse: float
    frame_score: float
    smoothed_score: float
    threshold_used: float
    is_anomaly: bool
    spatial_error_map: np.ndarray
    person_scores: List[Dict[str, Any]]
    peak_bbox: Optional[Dict[str, float]]


@dataclass
class IncidentSegment:
    start_timestamp_sec: float
    end_timestamp_sec: float
    peak_score: float
    threshold_used: float
    severity: str
    bounding_box: Optional[Dict[str, float]]
    explanation: str
    peak_frame_index: int


def _severity_from_score(peak_score: float, threshold: float) -> str:
    margin = peak_score - threshold
    if peak_score >= 0.90 or margin >= 0.25:
        return "critical"
    if peak_score >= 0.80 or margin >= 0.15:
        return "high"
    if peak_score >= 0.68 or margin >= 0.06:
        return "medium"
    return "low"


class AnomalyScorer:
    """Computes frame-level and object-level anomaly scores with adaptive thresholding and smoothing."""

    def __init__(
        self,
        base_threshold: float = 0.65,
        adaptive_enabled: bool = True,
        ema_alpha: float = 0.45,
        min_duration_sec: float = 1.0,
        calibration: Optional[Dict[str, float]] = None,
    ) -> None:
        self.base_threshold = base_threshold
        self.adaptive_enabled = adaptive_enabled
        self.ema_alpha = ema_alpha
        self.min_duration_sec = min_duration_sec
        self.calibration = calibration or {
            "error_mean": 0.015,
            "error_std": 0.010,
        }
        self._ema_score: Optional[float] = None
        self._score_history: List[float] = []

    def reset(self) -> None:
        self._ema_score = None
        self._score_history.clear()

    def _calibrate_mse(self, mse: float) -> float:
        mean = float(self.calibration.get("error_mean", 0.015))
        std = max(float(self.calibration.get("error_std", 0.010)), 1e-5)
        z = (mse - mean) / std
        score = float(1.0 / (1.0 + np.exp(-0.75 * (z - 2.0))))
        return float(np.clip(score, 0.0, 1.0))

    def _compute_adaptive_threshold(self) -> float:
        if not self.adaptive_enabled or len(self._score_history) < 8:
            return self.base_threshold
        recent = np.array(self._score_history[-60:], dtype=np.float32)
        med = float(np.median(recent))
        mad = float(np.median(np.abs(recent - med)))
        adaptive = med + 2.8 * max(mad, 0.03)
        # Keep adaptive threshold anchored near camera's configured threshold
        blended = 0.6 * self.base_threshold + 0.4 * adaptive
        return float(np.clip(blended, max(0.35, self.base_threshold - 0.12), min(0.95, self.base_threshold + 0.15)))

    def score_frame(
        self,
        frame_features: FrameFeatures,
        reconstruction: Optional[np.ndarray],
        frame_shape: Tuple[int, int],
        demo_motion_fallback: bool = False,
    ) -> FrameAnomalyResult:
        h, w = frame_shape
        if reconstruction is not None:
            diff = (frame_features.model_input_tensor - reconstruction) ** 2
            spatial_small = np.mean(diff, axis=0)  # (H_in, W_in)
            raw_mse = float(np.mean(spatial_small))
            frame_score = self._calibrate_mse(raw_mse)
        elif demo_motion_fallback:
            # Explicit demo fallback when no trained checkpoint exists:
            # uses genuine Farneback optical flow energy in active regions (never hardcoded fake detections)
            flow_small = cv2.resize(
                frame_features.flow_magnitude_map,
                (frame_features.model_input_tensor.shape[2], frame_features.model_input_tensor.shape[1]),
                interpolation=cv2.INTER_AREA,
            )
            spatial_small = np.clip(flow_small / 8.0, 0.0, 1.0).astype(np.float32)
            active_energy = float(0.35 * np.mean(spatial_small) + 0.65 * np.percentile(spatial_small, 97))
            raw_mse = active_energy
            frame_score = float(np.clip(1.0 / (1.0 + np.exp(-5.0 * (active_energy - 0.32))), 0.0, 1.0))
        else:
            spatial_small = np.zeros(
                (frame_features.model_input_tensor.shape[1], frame_features.model_input_tensor.shape[2]),
                dtype=np.float32,
            )
            raw_mse = 0.0
            frame_score = 0.0

        spatial_full = cv2.resize(spatial_small, (w, h), interpolation=cv2.INTER_CUBIC)
        spatial_max = float(np.max(spatial_full))
        spatial_norm = spatial_full / max(spatial_max, 1e-6)

        if self._ema_score is None:
            smoothed = frame_score
        else:
            smoothed = self.ema_alpha * frame_score + (1.0 - self.ema_alpha) * self._ema_score
        self._ema_score = smoothed

        threshold_used = self._compute_adaptive_threshold()
        self._score_history.append(frame_score)

        # Object-level scoring per tracked person
        person_scores: List[Dict[str, Any]] = []
        peak_bbox: Optional[Dict[str, float]] = None
        highest_obj_score = -1.0

        for pf in frame_features.person_features:
            x1, y1, x2, y2 = pf.bbox
            ix1 = max(0, min(w - 1, int(x1)))
            iy1 = max(0, min(h - 1, int(y1)))
            ix2 = max(ix1 + 1, min(w, int(x2)))
            iy2 = max(iy1 + 1, min(h, int(y2)))
            roi_err = float(np.mean(spatial_norm[iy1:iy2, ix1:ix2]))
            motion_factor = float(np.clip(pf.speed_px_per_sec / 250.0, 0.0, 1.0))
            obj_score = float(np.clip(0.65 * frame_score + 0.20 * roi_err + 0.15 * motion_factor, 0.0, 1.0))

            entry = {
                "track_id": pf.track_id,
                "bbox": [round(v, 1) for v in pf.bbox],
                "confidence": round(pf.confidence, 3),
                "speed_px_per_sec": pf.speed_px_per_sec,
                "acceleration_px_per_sec2": pf.acceleration_px_per_sec2,
                "flow_magnitude_mean": pf.flow_magnitude_mean,
                "object_anomaly_score": round(obj_score, 4),
            }
            person_scores.append(entry)
            if obj_score > highest_obj_score:
                highest_obj_score = obj_score
                peak_bbox = {
                    "x1": round(x1, 1),
                    "y1": round(y1, 1),
                    "x2": round(x2, 1),
                    "y2": round(y2, 1),
                    "track_id": pf.track_id,
                }

        # If no person bbox was detected but spatial anomaly exists, localize peak spatial region
        smoothed_out = round(smoothed, 4)
        threshold_out = round(threshold_used, 4)
        is_anomaly = bool(smoothed_out >= threshold_out)

        if peak_bbox is None and is_anomaly and spatial_max > 0:
            py, px = np.unravel_index(np.argmax(spatial_full), spatial_full.shape)
            box_r = max(24, min(w, h) // 6)
            peak_bbox = {
                "x1": float(max(0, px - box_r)),
                "y1": float(max(0, py - box_r)),
                "x2": float(min(w, px + box_r)),
                "y2": float(min(h, py + box_r)),
            }

        return FrameAnomalyResult(
            frame_index=frame_features.frame_index,
            timestamp_sec=frame_features.timestamp_sec,
            raw_mse=round(raw_mse, 6),
            frame_score=round(frame_score, 4),
            smoothed_score=smoothed_out,
            threshold_used=threshold_out,
            is_anomaly=is_anomaly,
            spatial_error_map=spatial_norm,
            person_scores=person_scores,
            peak_bbox=peak_bbox,
        )

    def extract_incident_segments(
        self,
        frame_results: List[FrameAnomalyResult],
        inference_mode: str,
    ) -> List[IncidentSegment]:
        """Group consecutive anomalous frames and filter out segments shorter than min_duration_sec."""
        segments: List[IncidentSegment] = []
        active: List[FrameAnomalyResult] = []

        def _flush(group: List[FrameAnomalyResult]) -> None:
            if not group:
                return
            start_ts = group[0].timestamp_sec
            end_ts = group[-1].timestamp_sec
            duration = end_ts - start_ts
            if duration < self.min_duration_sec and len(group) < 2:
                return
            if self.min_duration_sec > 0 and duration < self.min_duration_sec:
                return
            peak_frame = max(group, key=lambda r: r.smoothed_score)
            severity = _severity_from_score(peak_frame.smoothed_score, peak_frame.threshold_used)
            method_label = (
                "Unsupervised autoencoder reconstruction error"
                if inference_mode == "trained"
                else "Demo optical-flow motion energy (no trained checkpoint)"
            )
            explanation = (
                f"{method_label} reached smoothed score {peak_frame.smoothed_score:.3f} "
                f"(threshold {peak_frame.threshold_used:.3f}) for {max(duration, 0.2):.1f}s."
            )
            segments.append(
                IncidentSegment(
                    start_timestamp_sec=round(start_ts, 3),
                    end_timestamp_sec=round(end_ts, 3),
                    peak_score=round(peak_frame.smoothed_score, 4),
                    threshold_used=round(peak_frame.threshold_used, 4),
                    severity=severity,
                    bounding_box=peak_frame.peak_bbox,
                    explanation=explanation,
                    peak_frame_index=peak_frame.frame_index,
                )
            )

        for res in frame_results:
            if res.is_anomaly:
                active.append(res)
            else:
                _flush(active)
                active = []
        _flush(active)
        return segments


def render_heatmap_overlay(frame_bgr: np.ndarray, spatial_norm: np.ndarray) -> bytes:
    """Render an anomaly heatmap overlay JPEG image."""
    uint8_map = np.clip(spatial_norm * 255.0, 0, 255).astype(np.uint8)
    colored = cv2.applyColorMap(uint8_map, cv2.COLORMAP_JET)
    blended = cv2.addWeighted(frame_bgr, 0.65, colored, 0.35, 0)
    ok, buf = cv2.imencode(".jpg", blended)
    if not ok:
        raise RuntimeError("Failed to encode heatmap image.")
    return buf.tobytes()
