from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List

import cv2
import numpy as np


@dataclass
class PersonDetection:
    bbox: List[float]  # [x1, y1, x2, y2] in pixel coordinates
    confidence: float
    timestamp_sec: float


class PersonDetector:
    """Person detector powered by YOLOv8 with offline OpenCV HOG/MOG2 fallback.

    Performs person-only bounding-box detection (no face recognition or biometric extraction).
    """

    def __init__(
        self,
        model_path: str = "yolov8n.pt",
        device: str = "auto",
        conf_threshold: float = 0.35,
        allow_fallback: bool = True,
    ) -> None:
        self.model_path = model_path
        self.device = device
        self.conf_threshold = conf_threshold
        self.allow_fallback = allow_fallback
        self.backend_name = "uninitialized"
        self._yolo = None
        self._hog = None
        self._mog2 = None
        self._init_detector()

    def _init_detector(self) -> None:
        weights_exist_locally = Path(self.model_path).exists()
        try:
            from ultralytics import YOLO

            if weights_exist_locally:
                self._yolo = YOLO(self.model_path)
                self.backend_name = "yolov8"
                return
        except Exception:
            pass

        if self.allow_fallback:
            if hasattr(cv2, "HOGDescriptor"):
                try:
                    hog = cv2.HOGDescriptor()
                    hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
                    self._hog = hog
                    self.backend_name = "opencv_hog_fallback"
                    return
                except Exception:
                    pass
            self._mog2 = cv2.createBackgroundSubtractorMOG2(
                history=120, varThreshold=28, detectShadows=False
            )
            self.backend_name = "opencv_mog2_fallback"
        else:
            raise RuntimeError(
                f"YOLOv8 weights not found at '{self.model_path}' and fallback disabled."
            )

    def detect(self, frame_bgr: np.ndarray, timestamp_sec: float) -> List[PersonDetection]:
        if self._yolo is not None:
            results = self._yolo.predict(
                source=frame_bgr,
                classes=[0],  # COCO person class only
                conf=self.conf_threshold,
                verbose=False,
                device=None if self.device == "auto" else self.device,
            )
            detections: List[PersonDetection] = []
            if results:
                boxes = results[0].boxes
                if boxes is not None:
                    for box in boxes:
                        xyxy = box.xyxy[0].tolist()
                        conf = float(box.conf[0].item())
                        detections.append(
                            PersonDetection(
                                bbox=[float(v) for v in xyxy],
                                confidence=conf,
                                timestamp_sec=timestamp_sec,
                            )
                        )
            return detections

        if self._hog is not None:
            h, w = frame_bgr.shape[:2]
            if w >= 64 and h >= 128:
                rects, weights = self._hog.detectMultiScale(
                    frame_bgr,
                    winStride=(8, 8),
                    padding=(4, 4),
                    scale=1.05,
                )
                detections = []
                for (x, y, bw, bh), weight in zip(rects, weights):
                    score = float(1.0 / (1.0 + np.exp(-float(weight))))
                    if score >= self.conf_threshold:
                        detections.append(
                            PersonDetection(
                                bbox=[float(x), float(y), float(x + bw), float(y + bh)],
                                confidence=round(score, 4),
                                timestamp_sec=timestamp_sec,
                            )
                        )
                return detections

        if self._mog2 is not None:
            fg_mask = self._mog2.apply(frame_bgr)
            kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
            fg_clean = cv2.morphologyEx(fg_mask, cv2.MORPH_OPEN, kernel)
            fg_clean = cv2.dilate(fg_clean, kernel, iterations=2)
            contours, _ = cv2.findContours(
                fg_clean, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
            )
            h, w = frame_bgr.shape[:2]
            min_area = max(180.0, 0.002 * h * w)
            detections = []
            for cnt in contours:
                area = cv2.contourArea(cnt)
                if area < min_area:
                    continue
                x, y, bw, bh = cv2.boundingRect(cnt)
                conf = float(np.clip(0.45 + 0.45 * (area / (0.08 * h * w)), 0.45, 0.92))
                detections.append(
                    PersonDetection(
                        bbox=[float(x), float(y), float(x + bw), float(y + bh)],
                        confidence=round(conf, 4),
                        timestamp_sec=timestamp_sec,
                    )
                )
            return detections

        return []
