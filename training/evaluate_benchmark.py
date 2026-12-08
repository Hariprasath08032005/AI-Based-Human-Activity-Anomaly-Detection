"""Evaluate trained anomaly detection model and generate metrics + markdown report."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ai_engine.dataset import load_benchmark_ground_truth
from ai_engine.evaluate import compute_evaluation_metrics
from ai_engine.inference import AnomalyInferencePipeline
from backend.app.services.video_ingestion import sample_video_frames


def run_evaluation(
    video_path: Path,
    ground_truth_path: Path,
    checkpoint_path: Path,
    report_path: Path,
    *,
    threshold: float = 0.65,
    metrics_json_path: Path | None = None,
) -> dict:
    if ground_truth_path.suffix.lower() == ".json":
        gt = json.loads(ground_truth_path.read_text(encoding="utf-8"))
        src_fps = float(gt.get("fps", 10.0))
    else:
        src_fps = 10.0
    gt_labels = load_benchmark_ground_truth(ground_truth_path)

    frames = sample_video_frames(
        video_path,
        target_fps=src_fps,
        target_width=640,
        target_height=360,
    )

    pipeline = AnomalyInferencePipeline(
        checkpoint_path=checkpoint_path,
        allow_demo_fallback=False,
    )

    t_start = time.perf_counter()
    output = pipeline.process_frames(
        frames,
        anomaly_threshold=threshold,
        adaptive_threshold_enabled=True,
        min_anomaly_duration_sec=0.5,
    )
    total_sec = time.perf_counter() - t_start

    frame_results = output["frame_results"]
    y_true = []
    y_scores = []
    for fr in frame_results:
        idx = min(fr.frame_index, len(gt_labels) - 1)
        y_true.append(int(gt_labels[idx]))
        y_scores.append(float(fr.smoothed_score))

    avg_lat = float(output["avg_latency_ms"])
    report = compute_evaluation_metrics(
        y_true,
        y_scores,
        threshold=threshold,
        fps=src_fps,
        latencies_ms=[avg_lat],
    )
    metrics = report.to_dict()
    metrics["inference_mode"] = output["inference_mode"]
    metrics["detector_backend"] = output["detector_backend"]
    metrics["total_eval_wall_sec"] = round(total_sec, 3)
    metrics["incidents_detected"] = len(output["incidents"])

    report_path.parent.mkdir(parents=True, exist_ok=True)
    md = f"""# Model Evaluation Report

## Overview
- **Model Checkpoint**: `{checkpoint_path.name}`
- **Inference Mode**: `{metrics['inference_mode']}`
- **Person Detector Backend**: `{metrics['detector_backend']}`
- **Evaluation Footage**: `{video_path.name}` ({metrics['total_frames']} sampled frames, {metrics['anomaly_frames']} anomalous ground-truth frames)

## Quantitative Metrics

| Metric | Value |
| --- | ---: |
| **Frame-level ROC-AUC** | {metrics['frame_auc']:.4f} |
| **Equal Error Rate (EER)** | {metrics['eer']:.4f} |
| **Precision** | {metrics['precision']:.4f} |
| **Recall** | {metrics['recall']:.4f} |
| **F1-Score** | {metrics['f1_score']:.4f} |
| **False Alarms per Hour** | {metrics['false_alarms_per_hour']:.2f} |
| **Average Frame Latency (ms)** | {metrics['avg_inference_latency_ms']:.2f} ms |
| **Threshold Used** | {metrics['threshold_used']:.4f} |
| **Incidents Generated** | {metrics['incidents_detected']} |

## Notes & Scope
- Metrics above are measured on the synthetic benchmark clip (`{video_path.name}`).
- Public academic datasets (UCSD Ped1/Ped2, CUHK Avenue, ShanghaiTech Campus) are supported via `ai_engine/dataset.py` and documented in `data/datasets/README.md`.
- Do not extrapolate sub-second latency or cross-scene generalization beyond evaluated hardware and scenes.
"""
    report_path.write_text(md, encoding="utf-8")
    if metrics_json_path is not None:
        metrics_json_path.parent.mkdir(parents=True, exist_ok=True)
        metrics_json_path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate trained anomaly detection model.")
    parser.add_argument("--video", default=str(ROOT / "data" / "samples" / "anomaly_test.mp4"))
    parser.add_argument("--gt", default=str(ROOT / "data" / "samples" / "anomaly_ground_truth.json"))
    parser.add_argument(
        "--checkpoint",
        default=str(ROOT / "data" / "storage" / "models" / "conv_autoencoder_baseline.pt"),
    )
    parser.add_argument("--report", default=str(ROOT / "docs" / "EVALUATION_REPORT.md"))
    parser.add_argument("--threshold", type=float, default=0.65)
    args = parser.parse_args()

    metrics = run_evaluation(
        Path(args.video),
        Path(args.gt),
        Path(args.checkpoint),
        Path(args.report),
        threshold=args.threshold,
        metrics_json_path=ROOT / "data" / "storage" / "models" / "evaluation_metrics.json",
    )
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
