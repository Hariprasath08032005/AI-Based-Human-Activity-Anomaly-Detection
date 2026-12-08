from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

import numpy as np
from sklearn.metrics import (
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
    roc_curve,
)


@dataclass
class EvaluationReport:
    frame_auc: float
    eer: float
    precision: float
    recall: float
    f1_score: float
    false_alarms_per_hour: float
    avg_inference_latency_ms: float
    threshold_used: float
    total_frames: int
    anomaly_frames: int

    def to_dict(self) -> Dict[str, float | int]:
        return {
            "frame_auc": round(self.frame_auc, 4),
            "eer": round(self.eer, 4),
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "f1_score": round(self.f1_score, 4),
            "false_alarms_per_hour": round(self.false_alarms_per_hour, 2),
            "avg_inference_latency_ms": round(self.avg_inference_latency_ms, 2),
            "threshold_used": round(self.threshold_used, 4),
            "total_frames": self.total_frames,
            "anomaly_frames": self.anomaly_frames,
        }


def compute_evaluation_metrics(
    y_true: List[int] | np.ndarray,
    y_scores: List[float] | np.ndarray,
    *,
    threshold: float = 0.65,
    fps: float = 5.0,
    latencies_ms: List[float] | None = None,
) -> EvaluationReport:
    """Compute Frame-level AUC, EER, Precision, Recall, F1, False Alarms/hr, and Latency."""
    y_t = np.asarray(y_true, dtype=np.int32)
    y_s = np.asarray(y_scores, dtype=np.float32)

    if len(y_t) == 0:
        raise ValueError("Cannot evaluate empty label/score arrays.")

    unique_classes = np.unique(y_t)
    if len(unique_classes) > 1:
        auc = float(roc_auc_score(y_t, y_s))
        fpr, tpr, _ = roc_curve(y_t, y_s)
        fnr = 1.0 - tpr
        eer_idx = int(np.nanargmin(np.abs(fnr - fpr)))
        eer = float(0.5 * (fpr[eer_idx] + fnr[eer_idx]))
    else:
        auc = 0.0
        eer = 1.0

    y_pred = (y_s >= threshold).astype(np.int32)
    prec = float(precision_score(y_t, y_pred, zero_division=0))
    rec = float(recall_score(y_t, y_pred, zero_division=0))
    f1 = float(f1_score(y_t, y_pred, zero_division=0))

    # Count false-alarm events (contiguous false-positive segments) per hour of footage
    false_positives = (y_pred == 1) & (y_t == 0)
    fa_events = 0
    in_fa = False
    for fp_flag in false_positives:
        if fp_flag and not in_fa:
            fa_events += 1
            in_fa = True
        elif not fp_flag:
            in_fa = False

    duration_hours = max((len(y_t) / max(fps, 0.1)) / 3600.0, 1e-4)
    fa_per_hour = float(fa_events / duration_hours)
    avg_lat = float(np.mean(latencies_ms)) if latencies_ms else 0.0

    return EvaluationReport(
        frame_auc=auc,
        eer=eer,
        precision=prec,
        recall=rec,
        f1_score=f1,
        false_alarms_per_hour=fa_per_hour,
        avg_inference_latency_ms=avg_lat,
        threshold_used=threshold,
        total_frames=int(len(y_t)),
        anomaly_frames=int(np.sum(y_t)),
    )
