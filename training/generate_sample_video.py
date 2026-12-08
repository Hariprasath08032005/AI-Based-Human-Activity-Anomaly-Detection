"""Generate reproducible synthetic surveillance sample videos for training, testing, and demo.

Produces:
- data/samples/normal_walkway.mp4 (normal walking activity only, for unsupervised training)
- data/samples/anomaly_test.mp4 (normal walking + rapid sprint/erratic burst anomaly + ground truth)
- data/samples/anomaly_ground_truth.json (frame-level binary ground truth labels for benchmarking)
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import List, Tuple

import cv2
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
SAMPLES_DIR = ROOT / "data" / "samples"


def _draw_background(width: int = 640, height: int = 360) -> np.ndarray:
    img = np.zeros((height, width, 3), dtype=np.uint8)
    # Subtle surveillance corridor background
    img[:, :] = (34, 38, 44)
    cv2.rectangle(img, (0, 210), (width, height), (52, 58, 66), -1)
    cv2.line(img, (0, 210), (width, 210), (85, 95, 108), 2)
    # Restricted zone floor marker (right side)
    cv2.rectangle(img, (430, 220), (610, 345), (45, 50, 95), 2)
    cv2.putText(
        img,
        "WALKWAY ZONE",
        (20, 30),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.6,
        (160, 175, 195),
        1,
        cv2.LINE_AA,
    )
    return img


def _draw_person_silhouette(
    frame: np.ndarray,
    cx: int,
    cy: int,
    scale: float = 1.0,
    stride_phase: float = 0.0,
    color: Tuple[int, int, int] = (210, 215, 225),
) -> None:
    head_r = int(10 * scale)
    torso_h = int(34 * scale)
    torso_w = int(14 * scale)
    leg_len = int(28 * scale)
    leg_swing = int(10 * scale * np.sin(stride_phase))

    # Head
    cv2.circle(frame, (cx, cy - torso_h - head_r), head_r, color, -1)
    # Torso
    cv2.rectangle(
        frame,
        (cx - torso_w // 2, cy - torso_h),
        (cx + torso_w // 2, cy),
        color,
        -1,
    )
    # Legs
    cv2.line(frame, (cx - 4, cy), (cx - 4 - leg_swing, cy + leg_len), color, max(3, int(4 * scale)))
    cv2.line(frame, (cx + 4, cy), (cx + 4 + leg_swing, cy + leg_len), color, max(3, int(4 * scale)))
    # Arms
    cv2.line(
        frame,
        (cx - torso_w // 2, cy - torso_h + 6),
        (cx - torso_w // 2 - leg_swing // 2, cy - 8),
        color,
        max(2, int(3 * scale)),
    )
    cv2.line(
        frame,
        (cx + torso_w // 2, cy - torso_h + 6),
        (cx + torso_w // 2 + leg_swing // 2, cy - 8),
        color,
        max(2, int(3 * scale)),
    )


def generate_normal_video(output_path: Path, fps: float = 10.0, seconds: float = 6.0) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    width, height = 640, 360
    total_frames = int(fps * seconds)
    bg = _draw_background(width, height)

    writer = cv2.VideoWriter(
        str(output_path),
        cv2.VideoWriter_fourcc(*"mp4v"),
        fps,
        (width, height),
    )
    for i in range(total_frames):
        frame = bg.copy()
        # Person 1: steady slow walk left -> right
        x1 = int(60 + (i / max(total_frames - 1, 1)) * 340)
        _draw_person_silhouette(frame, x1, 265, scale=1.0, stride_phase=i * 0.45)
        # Person 2: steady slow walk right -> left in background
        x2 = int(380 - (i / max(total_frames - 1, 1)) * 220)
        _draw_person_silhouette(frame, x2, 235, scale=0.85, stride_phase=i * 0.40, color=(180, 190, 205))
        writer.write(frame)
    writer.release()
    return output_path


def generate_anomaly_test_video(
    output_path: Path, gt_path: Path, fps: float = 10.0, seconds: float = 7.0
) -> Tuple[Path, Path]:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    width, height = 640, 360
    total_frames = int(fps * seconds)
    bg = _draw_background(width, height)

    writer = cv2.VideoWriter(
        str(output_path),
        cv2.VideoWriter_fourcc(*"mp4v"),
        fps,
        (width, height),
    )
    labels: List[int] = []

    for i in range(total_frames):
        frame = bg.copy()
        t = i / fps
        # Normal pedestrian walking calmly throughout
        x_norm = int(60 + (i / max(total_frames - 1, 1)) * 300)
        _draw_person_silhouette(frame, x_norm, 260, scale=0.95, stride_phase=i * 0.4)

        is_anom = 1 if (2.5 <= t <= 5.0) else 0
        labels.append(is_anom)

        if is_anom:
            # High-speed erratic runner / restricted zone intrusion + bright motion pulse
            local_t = t - 2.5
            rx = int(430 + 140 * abs(np.sin(local_t * 3.8)))
            ry = int(265 + 28 * np.cos(local_t * 5.2))
            _draw_person_silhouette(
                frame, rx, ry, scale=1.15, stride_phase=i * 1.6, color=(240, 240, 255)
            )
            # Second erratic figure simulating sudden unusual commotion
            rx2 = int(520 - 110 * abs(np.cos(local_t * 3.2)))
            _draw_person_silhouette(
                frame, rx2, 285, scale=1.1, stride_phase=i * 1.8, color=(220, 235, 255)
            )

        writer.write(frame)
    writer.release()

    gt_payload = {
        "video_filename": output_path.name,
        "fps": fps,
        "total_frames": total_frames,
        "anomaly_window_sec": [2.5, 5.0],
        "frame_labels": labels,
    }
    gt_path.write_text(json.dumps(gt_payload, indent=2), encoding="utf-8")
    return output_path, gt_path


if __name__ == "__main__":
    norm = generate_normal_video(SAMPLES_DIR / "normal_walkway.mp4")
    anom, gt = generate_anomaly_test_video(
        SAMPLES_DIR / "anomaly_test.mp4", SAMPLES_DIR / "anomaly_ground_truth.json"
    )
    print(f"Generated normal sample: {norm}")
    print(f"Generated anomaly sample: {anom} with ground truth: {gt}")
