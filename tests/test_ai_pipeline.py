from __future__ import annotations

from pathlib import Path
import tempfile

import numpy as np

from ai_engine.detector import PersonDetection
from ai_engine.evaluate import compute_evaluation_metrics
from ai_engine.inference import AnomalyInferencePipeline
from ai_engine.models.autoencoder import ConvAutoencoder, load_autoencoder_checkpoint, save_autoencoder_checkpoint
from ai_engine.models.onnx_export import ONNXAutoencoderRunner, export_to_onnx
from ai_engine.tracker import ByteTrackTracker
from backend.app.services.video_ingestion import sample_video_frames
from training.generate_sample_video import generate_anomaly_test_video, generate_normal_video
from training.train_autoencoder import train_autoencoder


def test_bytetrack_ephemeral_tracking():
    tracker = ByteTrackTracker(high_conf_thresh=0.5, low_conf_thresh=0.2, iou_threshold=0.2)
    f1 = [PersonDetection(bbox=[100, 100, 150, 220], confidence=0.85, timestamp_sec=0.0)]
    t1 = tracker.update(f1, 0.0)
    assert len(t1) == 1
    first_id = t1[0].track_id

    # Low-confidence occlusion recovery in frame 2 (core ByteTrack behavior)
    f2 = [PersonDetection(bbox=[108, 102, 158, 222], confidence=0.30, timestamp_sec=0.2)]
    t2 = tracker.update(f2, 0.2)
    assert len(t2) == 1
    assert t2[0].track_id == first_id


def test_autoencoder_train_onnx_and_inference():
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        norm_vid = generate_normal_video(tmp / "normal.mp4", fps=8.0, seconds=2.0)
        anom_vid, _ = generate_anomaly_test_video(
            tmp / "anomaly.mp4", tmp / "gt.json", fps=8.0, seconds=6.0
        )

        summary = train_autoencoder(
            [norm_vid],
            tmp / "models",
            epochs=4,
            batch_size=8,
            input_size=64,
        )
        ckpt_path = Path(summary["checkpoint_path"])
        onnx_path = Path(summary["onnx_path"])
        assert ckpt_path.exists()
        assert onnx_path.exists()

        model, calib, _ = load_autoencoder_checkpoint(ckpt_path)
        assert "error_mean" in calib
        runner = ONNXAutoencoderRunner(onnx_path)
        out = runner.reconstruct(np.zeros((2, 4, 64, 64), dtype=np.float32))
        assert out.shape == (2, 4, 64, 64)

        frames = sample_video_frames(anom_vid, target_fps=5.0, target_width=320, target_height=180)
        pipeline = AnomalyInferencePipeline(checkpoint_path=ckpt_path, allow_demo_fallback=False)
        res = pipeline.process_frames(
            frames,
            anomaly_threshold=0.55,
            adaptive_threshold_enabled=True,
            min_anomaly_duration_sec=0.4,
        )
        assert res["inference_mode"] == "trained"
        assert len(res["frame_results"]) == len(frames)
        assert res["avg_latency_ms"] > 0


def test_evaluation_metrics_computation():
    y_true = [0, 0, 0, 0, 1, 1, 1, 1, 0, 0]
    y_scores = [0.1, 0.2, 0.15, 0.3, 0.85, 0.92, 0.88, 0.79, 0.2, 0.1]
    report = compute_evaluation_metrics(
        y_true, y_scores, threshold=0.65, fps=5.0, latencies_ms=[12.0, 14.0]
    )
    assert report.frame_auc == 1.0
    assert report.eer == 0.0
    assert report.precision == 1.0
    assert report.recall == 1.0
    assert report.f1_score == 1.0
    assert report.false_alarms_per_hour == 0.0
