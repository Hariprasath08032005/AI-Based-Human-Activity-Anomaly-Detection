from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np
import torch

from ai_engine.detector import PersonDetector
from ai_engine.features import FeatureExtractor
from ai_engine.models.autoencoder import (
    load_autoencoder_checkpoint,
    load_autoencoder_metadata,
)
from ai_engine.models.onnx_export import ONNXAutoencoderRunner
from ai_engine.pose import PoseExtractor
from ai_engine.scoring import (
    AnomalyScorer,
    FrameAnomalyResult,
    IncidentSegment,
    render_heatmap_overlay,
)
from ai_engine.tracker import ByteTrackTracker


class AnomalyInferencePipeline:
    """Unified CV + Unsupervised Anomaly Detection inference pipeline.

    Operates in one of three explicit modes:
    - "trained": Uses a registered PyTorch or ONNX autoencoder checkpoint.
    - "demo_mode": No trained checkpoint exists; runs real YOLOv8/HOG + ByteTrack + Farneback
      optical flow scoring explicitly labeled as Demo Mode.
    - "not_trained": No checkpoint and demo fallback disabled (detections + tracking only).
    """

    def __init__(
        self,
        checkpoint_path: Optional[str | Path] = None,
        onnx_path: Optional[str | Path] = None,
        yolo_model_path: str = "yolov8n.pt",
        pose_model_path: str = "yolov8n-pose.pt",
        enable_pose: bool = False,
        device: str = "auto",
        input_size: int = 64,
        allow_demo_fallback: bool = True,
    ) -> None:
        if device == "auto":
            self.device = "cuda" if torch.cuda.is_available() else "cpu"
        else:
            self.device = device

        self.input_size = input_size
        self.torch_model = None
        self.onnx_runner = None
        self.calibration: Dict[str, float] = {}
        self.inference_mode = "not_trained"

        if onnx_path and Path(onnx_path).exists():
            self.onnx_runner = ONNXAutoencoderRunner(onnx_path)
            onnx_shape = self.onnx_runner.session.get_inputs()[0].shape
            if len(onnx_shape) == 4 and isinstance(onnx_shape[-1], int) and onnx_shape[-1] > 0:
                self.input_size = int(onnx_shape[-1])
            if checkpoint_path and Path(checkpoint_path).exists():
                self.calibration, _, ckpt_input_size = load_autoencoder_metadata(checkpoint_path)
                if ckpt_input_size > 0:
                    self.input_size = ckpt_input_size
            self.inference_mode = "trained"
        elif checkpoint_path and Path(checkpoint_path).exists():
            self.torch_model, self.calibration, meta = load_autoencoder_checkpoint(
                checkpoint_path, device=self.device
            )
            self.input_size = int(getattr(self.torch_model, "input_size", input_size))
            self.inference_mode = "trained"
        elif allow_demo_fallback:
            self.inference_mode = "demo_mode"

        self.detector = PersonDetector(model_path=yolo_model_path, device=self.device)
        self.tracker = ByteTrackTracker()
        self.feature_extractor = FeatureExtractor(
            input_size=self.input_size, include_flow_channel=True
        )
        self.pose_extractor = PoseExtractor(
            enabled=enable_pose, model_path=pose_model_path, device=self.device
        )

    def _reconstruct(self, tensor_chw: np.ndarray) -> Optional[np.ndarray]:
        batch = tensor_chw[None, ...]
        if self.onnx_runner is not None:
            return self.onnx_runner.reconstruct(batch)[0]
        if self.torch_model is not None:
            with torch.no_grad():
                x = torch.from_numpy(batch).to(self.device)
                out = self.torch_model(x)
                return out.squeeze(0).cpu().numpy()
        return None

    def process_frames(
        self,
        frames: List[Tuple[int, float, np.ndarray]],
        *,
        anomaly_threshold: float = 0.65,
        adaptive_threshold_enabled: bool = True,
        min_anomaly_duration_sec: float = 1.0,
        roi_polygons: Optional[List[List[List[float]]]] = None,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> Dict[str, Any]:
        self.tracker.reset()
        self.feature_extractor.reset()
        scorer = AnomalyScorer(
            base_threshold=anomaly_threshold,
            adaptive_enabled=adaptive_threshold_enabled,
            min_duration_sec=min_anomaly_duration_sec,
            calibration=self.calibration,
        )

        frame_results: List[FrameAnomalyResult] = []
        latencies_ms: List[float] = []
        heatmaps: Dict[int, bytes] = {}
        total = len(frames)

        for idx_pos, (frame_index, timestamp_sec, frame_bgr) in enumerate(frames):
            t0 = time.perf_counter()
            masked_frame = self._apply_roi_mask(frame_bgr, roi_polygons)

            detections = self.detector.detect(masked_frame, timestamp_sec)
            tracked = self.tracker.update(detections, timestamp_sec)
            ff = self.feature_extractor.extract(
                masked_frame, tracked, frame_index, timestamp_sec
            )
            if self.pose_extractor.is_available:
                _ = self.pose_extractor.extract(masked_frame)

            recon = self._reconstruct(ff.model_input_tensor)
            res = scorer.score_frame(
                ff,
                recon,
                frame_shape=masked_frame.shape[:2],
                demo_motion_fallback=(self.inference_mode == "demo_mode"),
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            latencies_ms.append(elapsed_ms)
            frame_results.append(res)

            if res.is_anomaly:
                heatmaps[frame_index] = render_heatmap_overlay(
                    masked_frame, res.spatial_error_map
                )

            if progress_callback:
                progress_callback(idx_pos + 1, total)

        incidents: List[IncidentSegment] = scorer.extract_incident_segments(
            frame_results, inference_mode=self.inference_mode
        )
        avg_latency = float(np.mean(latencies_ms)) if latencies_ms else 0.0
        return {
            "inference_mode": self.inference_mode,
            "detector_backend": self.detector.backend_name,
            "pose_enabled": self.pose_extractor.is_available,
            "avg_latency_ms": round(avg_latency, 2),
            "frame_results": frame_results,
            "incidents": incidents,
            "heatmaps": heatmaps,
        }

    @staticmethod
    def _apply_roi_mask(
        frame_bgr: np.ndarray, roi_polygons: Optional[List[List[List[float]]]]
    ) -> np.ndarray:
        if not roi_polygons:
            return frame_bgr
        h, w = frame_bgr.shape[:2]
        mask = np.zeros((h, w), dtype=np.uint8)
        valid_poly = False
        for poly in roi_polygons:
            if len(poly) >= 3:
                # Support normalized [0..1] coordinates or pixel coordinates
                pts = []
                for x, y in poly:
                    px = int(x * w) if 0.0 <= x <= 1.0 else int(x)
                    py = int(y * h) if 0.0 <= y <= 1.0 else int(y)
                    pts.append([px, py])
                cv2.fillPoly(mask, [np.array(pts, dtype=np.int32)], 255)
                valid_poly = True
        if not valid_poly:
            return frame_bgr
        return cv2.bitwise_and(frame_bgr, frame_bgr, mask=mask)
