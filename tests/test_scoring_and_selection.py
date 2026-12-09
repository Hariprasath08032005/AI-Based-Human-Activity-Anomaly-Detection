from __future__ import annotations

from pathlib import Path
import tempfile

from fastapi.testclient import TestClient
import numpy as np
import pytest

from ai_engine.features import FrameFeatures
from ai_engine.inference import AnomalyInferencePipeline
from ai_engine.models.autoencoder import ConvAutoencoder, save_autoencoder_checkpoint
from ai_engine.models.onnx_export import export_to_onnx
from ai_engine.scoring import AnomalyScorer, _severity_from_score
from backend.app.core.database import SessionLocal
from backend.app.models.camera import Camera
from backend.app.models.incident import AnomalyDetection, Incident
from backend.app.services.storage import get_storage_backend
from backend.app.services.video_ingestion import sample_video_frames
from tests.conftest import login_token
from training.generate_sample_video import generate_anomaly_test_video, generate_normal_video


def _make_frame_features(frame_index: int, timestamp_sec: float, val: float = 0.0) -> FrameFeatures:
    tensor = np.full((4, 64, 64), val, dtype=np.float32)
    flow_map = np.zeros((180, 320), dtype=np.float32)
    return FrameFeatures(
        frame_index=frame_index,
        timestamp_sec=timestamp_sec,
        global_flow_mean=0.0,
        global_flow_max=0.0,
        flow_magnitude_map=flow_map,
        person_features=[],
        model_input_tensor=tensor,
    )


def test_onnx_loads_checkpoint_calibration_and_matches_torch():
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        vid = generate_normal_video(tmp / "norm.mp4", fps=8.0, seconds=2.0)
        frames = sample_video_frames(vid, target_fps=5.0, target_width=320, target_height=180)

        model = ConvAutoencoder(in_channels=4, latent_dim=32, input_size=64)
        model.eval()
        custom_calib = {
            "error_mean": 0.0025,
            "error_std": 0.0008,
            "error_p95": 0.0040,
            "error_p99": 0.0050,
        }
        ckpt_path = save_autoencoder_checkpoint(
            model, tmp / "model.pt", calibration=custom_calib
        )
        onnx_path = export_to_onnx(model, tmp / "model.onnx", input_size=64, in_channels=4)

        pipe_torch = AnomalyInferencePipeline(checkpoint_path=ckpt_path, allow_demo_fallback=False)
        pipe_onnx = AnomalyInferencePipeline(
            checkpoint_path=ckpt_path, onnx_path=onnx_path, allow_demo_fallback=False
        )

        assert pipe_onnx.inference_mode == "trained"
        assert pipe_onnx.calibration["error_mean"] == pytest.approx(custom_calib["error_mean"])
        assert pipe_onnx.calibration["error_std"] == pytest.approx(custom_calib["error_std"])
        assert pipe_onnx.input_size == pipe_torch.input_size == 64

        res_torch = pipe_torch.process_frames(
            frames, anomaly_threshold=0.65, adaptive_threshold_enabled=True, min_anomaly_duration_sec=0.4
        )
        res_onnx = pipe_onnx.process_frames(
            frames, anomaly_threshold=0.65, adaptive_threshold_enabled=True, min_anomaly_duration_sec=0.4
        )
        for ft, fo in zip(res_torch["frame_results"], res_onnx["frame_results"]):
            assert fo.frame_score == pytest.approx(ft.frame_score, abs=1e-3)
            assert fo.smoothed_score == pytest.approx(ft.smoothed_score, abs=1e-3)
            assert fo.threshold_used == pytest.approx(ft.threshold_used, abs=1e-3)
            assert fo.is_anomaly == ft.is_anomaly


def test_anomaly_scorer_threshold_equality_smoothing_adaptive_and_duration():
    # Calibration centered so mse=0.015 gives z=0 -> sigmoid(-1.5) ≈ 0.1824,
    # and choosing z such that frame_score == threshold_used tests >= boundary.
    calib = {"error_mean": 0.01, "error_std": 0.01}
    # At z = 2.0 (mse = 0.03), sigmoid(0) == 0.50 exactly.
    scorer = AnomalyScorer(
        base_threshold=0.50,
        adaptive_enabled=False,
        ema_alpha=0.45,
        min_duration_sec=0.4,
        calibration=calib,
    )
    zeros_recon = np.zeros((4, 64, 64), dtype=np.float32)

    # Frame 0: mse = 0.03 -> val = sqrt(0.03) -> frame_score == 0.50 == threshold_used
    eq_val = float(np.sqrt(0.03))
    r0 = scorer.score_frame(_make_frame_features(0, 0.0, eq_val), zeros_recon, frame_shape=(180, 320))
    assert r0.frame_score == 0.5
    assert r0.smoothed_score == 0.5
    assert r0.threshold_used == 0.5
    assert r0.is_anomaly is True

    # Frame 1: drop to zero -> smoothed = 0.45*frame + 0.55*0.5 < 0.5 -> segment length=1, duration=0.0 < 0.4
    r1 = scorer.score_frame(_make_frame_features(1, 0.2, 0.0), zeros_recon, frame_shape=(180, 320))
    assert r1.is_anomaly is False
    assert scorer.extract_incident_segments([r0, r1], inference_mode="trained") == []

    # High sustained burst for 0.6s (>= min_duration_sec=0.4) produces exactly 1 incident
    burst_scorer = AnomalyScorer(
        base_threshold=0.50,
        adaptive_enabled=False,
        ema_alpha=0.45,
        min_duration_sec=0.4,
        calibration=calib,
    )
    burst_frames = []
    for i, ts in enumerate([0.0, 0.2, 0.4, 0.6]):
        burst_frames.append(
            burst_scorer.score_frame(
                _make_frame_features(i, ts, eq_val if i == 0 else 0.5),
                zeros_recon,
                frame_shape=(180, 320),
            )
        )
    segments = burst_scorer.extract_incident_segments(burst_frames, inference_mode="trained")
    assert len(segments) == 1
    assert segments[0].start_timestamp_sec == 0.0
    assert segments[0].end_timestamp_sec == 0.6
    assert segments[0].peak_score == max(r.smoothed_score for r in burst_frames)

    # Adaptive threshold stays fixed at base_threshold for <8 history entries, then adapts within clamp bounds
    adap_scorer = AnomalyScorer(
        base_threshold=0.65,
        adaptive_enabled=True,
        ema_alpha=0.45,
        min_duration_sec=1.0,
        calibration=calib,
    )
    thresholds = []
    for i in range(12):
        res = adap_scorer.score_frame(
            _make_frame_features(i, i * 0.2, 0.01),
            zeros_recon,
            frame_shape=(180, 320),
        )
        thresholds.append(res.threshold_used)
    assert all(t == 0.65 for t in thresholds[:8])
    for t in thresholds[8:]:
        assert 0.53 <= t <= 0.80  # clamped to [max(0.35, 0.65-0.12), min(0.95, 0.65+0.15)]

    # Severity tier verification
    assert _severity_from_score(0.91, 0.80) == "critical"
    assert _severity_from_score(0.81, 0.70) == "high"
    assert _severity_from_score(0.69, 0.65) == "medium"
    assert _severity_from_score(0.66, 0.65) == "low"


def test_model_selection_camera_priority_global_fallback_and_missing_ckpt(client: TestClient):
    admin_tok = login_token(client, "admin_user", "AdminPass123!")
    op_tok = login_token(client, "operator_user", "OperatorPass123!")
    admin_h = {"Authorization": f"Bearer {admin_tok}"}
    op_h = {"Authorization": f"Bearer {op_tok}"}

    cam_a = client.post("/api/v1/cameras", headers=op_h, json={"name": "CAM-SEL-A"}).json()
    cam_b = client.post("/api/v1/cameras", headers=op_h, json={"name": "CAM-SEL-B"}).json()

    storage = get_storage_backend()
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        m_global = ConvAutoencoder(in_channels=4, latent_dim=16, input_size=64)
        m_cam_a = ConvAutoencoder(in_channels=4, latent_dim=16, input_size=64)
        g_ckpt = save_autoencoder_checkpoint(
            m_global, tmp / "global.pt", calibration={"error_mean": 0.01, "error_std": 0.005}
        )
        g_onnx = export_to_onnx(m_global, tmp / "global.onnx", input_size=64, in_channels=4)
        a_ckpt = save_autoencoder_checkpoint(
            m_cam_a, tmp / "cam_a.pt", calibration={"error_mean": 0.002, "error_std": 0.001}
        )
        a_onnx = export_to_onnx(m_cam_a, tmp / "cam_a.onnx", input_size=64, in_channels=4)

        storage.save_file("models/global_test.pt", g_ckpt)
        storage.save_file("models/global_test.onnx", g_onnx)
        storage.save_file("models/cam_a_test.pt", a_ckpt)
        storage.save_file("models/cam_a_test.onnx", a_onnx)

        norm_vid = generate_normal_video(tmp / "norm.mp4", fps=6.0, seconds=1.5)
        with open(norm_vid, "rb") as f1:
            vid_a = client.post(
                "/api/v1/videos/upload",
                headers=op_h,
                data={"camera_id": str(cam_a["id"]), "process_immediately": "false"},
                files={"file": ("norm_a.mp4", f1, "video/mp4")},
            ).json()
        with open(norm_vid, "rb") as f2:
            vid_b = client.post(
                "/api/v1/videos/upload",
                headers=op_h,
                data={"camera_id": str(cam_b["id"]), "process_immediately": "false"},
                files={"file": ("norm_b.mp4", f2, "video/mp4")},
            ).json()

    global_mv = client.post(
        "/api/v1/models",
        headers=admin_h,
        json={
            "name": "Global Baseline",
            "version": "1.0.0",
            "checkpoint_key": "models/global_test.pt",
            "onnx_key": "models/global_test.onnx",
            "status": "ready",
            "is_active": True,
        },
    ).json()

    # Inactive or failed camera-specific models must be ignored in favor of active global fallback
    client.post(
        "/api/v1/models",
        headers=admin_h,
        json={
            "name": "Inactive Scene",
            "camera_id": cam_a["id"],
            "version": "0.1.0",
            "checkpoint_key": "models/cam_a_test.pt",
            "status": "ready",
            "is_active": False,
        },
    )
    client.post(
        "/api/v1/models",
        headers=admin_h,
        json={
            "name": "Failed Scene",
            "camera_id": cam_a["id"],
            "version": "0.2.0",
            "checkpoint_key": "models/cam_a_test.pt",
            "status": "failed",
            "is_active": True,
        },
    )

    job_a_global = client.post(
        f"/api/v1/videos/{vid_a['id']}/process?sync=true", headers=op_h
    ).json()
    assert job_a_global["status"] == "completed"
    assert job_a_global["inference_mode"] == "trained"
    assert job_a_global["model_version_id"] == global_mv["id"]

    # Register active ready camera-specific model for cam_a; cam_a uses it, cam_b still falls back to global
    cam_a_mv = client.post(
        "/api/v1/models",
        headers=admin_h,
        json={
            "name": "Cam A Scene",
            "camera_id": cam_a["id"],
            "version": "1.0.0",
            "checkpoint_key": "models/cam_a_test.pt",
            "onnx_key": "models/cam_a_test.onnx",
            "status": "ready",
            "is_active": True,
        },
    ).json()

    job_a_scene = client.post(
        f"/api/v1/videos/{vid_a['id']}/process?sync=true", headers=op_h
    ).json()
    job_b_global = client.post(
        f"/api/v1/videos/{vid_b['id']}/process?sync=true", headers=op_h
    ).json()
    assert job_a_scene["model_version_id"] == cam_a_mv["id"]
    assert job_b_global["model_version_id"] == global_mv["id"]

    # Missing both onnx & pt files for active ready model fails safely without fabricating scores
    client.post(
        "/api/v1/models",
        headers=admin_h,
        json={
            "name": "Broken Scene",
            "camera_id": cam_b["id"],
            "version": "9.9.9",
            "checkpoint_key": "models/missing.pt",
            "onnx_key": "models/missing.onnx",
            "status": "ready",
            "is_active": True,
        },
    )
    # Create fresh video for cam_b so prior completed detections don't mix with failed assertion
    with tempfile.TemporaryDirectory() as tmpdir:
        norm_vid2 = generate_normal_video(Path(tmpdir) / "norm2.mp4", fps=6.0, seconds=1.5)
        with open(norm_vid2, "rb") as f3:
            vid_b2 = client.post(
                "/api/v1/videos/upload",
                headers=op_h,
                data={"camera_id": str(cam_b["id"]), "process_immediately": "false"},
                files={"file": ("norm_b2.mp4", f3, "video/mp4")},
            ).json()

    failed_job = client.post(
        f"/api/v1/videos/{vid_b2['id']}/process?sync=true", headers=op_h
    ).json()
    assert failed_job["status"] == "failed"
    assert "missing from storage" in (failed_job["error_message"] or "")
    db = SessionLocal()
    try:
        assert db.query(AnomalyDetection).filter(AnomalyDetection.video_id == vid_b2["id"]).count() == 0
    finally:
        db.close()


def test_reprocess_overlap_dedup_clip_failure_and_analytics_latest_job(
    client: TestClient, monkeypatch
):
    op_tok = login_token(client, "operator_user", "OperatorPass123!")
    op_h = {"Authorization": f"Bearer {op_tok}"}

    cam = client.post(
        "/api/v1/cameras",
        headers=op_h,
        json={
            "name": "CAM-REPROC-DEDUP",
            "anomaly_threshold": 0.45,
            "adaptive_threshold_enabled": False,
            "min_anomaly_duration_sec": 0.4,
            "target_fps": 8.0,
            "resolution_width": 640,
            "resolution_height": 360,
        },
    ).json()

    with tempfile.TemporaryDirectory() as tmpdir:
        anom_vid, _ = generate_anomaly_test_video(
            Path(tmpdir) / "anom.mp4", Path(tmpdir) / "gt.json", fps=8.0, seconds=6.0
        )
        with open(anom_vid, "rb") as f:
            vid = client.post(
                "/api/v1/videos/upload",
                headers=op_h,
                data={"camera_id": str(cam["id"]), "process_immediately": "false"},
                files={"file": ("anom.mp4", f, "video/mp4")},
            ).json()

    # Simulate clip extraction failure in pipeline; incident & notification must still persist
    monkeypatch.setattr(
        "backend.app.services.pipeline.extract_incident_clip_and_thumbnail",
        lambda **kwargs: (None, None, "Simulated codec error"),
    )
    j1 = client.post(f"/api/v1/videos/{vid['id']}/process?sync=true", headers=op_h).json()
    assert j1["status"] == "completed"

    incs_after_j1 = client.get("/api/v1/incidents", headers=op_h).json()
    assert len(incs_after_j1) == 1
    assert "[Clip extraction error: Simulated codec error]" in incs_after_j1[0]["explanation"]
    assert len(client.get("/api/v1/alerts", headers=op_h).json()) == 1

    # Slightly tighten camera threshold (shifted window >0.15s) and re-process -> overlap guard suppresses duplicate
    client.patch(
        f"/api/v1/cameras/{cam['id']}",
        headers=op_h,
        json={"anomaly_threshold": 0.55},
    )
    j2 = client.post(f"/api/v1/videos/{vid['id']}/process?sync=true", headers=op_h).json()
    assert j2["status"] == "completed"
    assert j2["id"] != j1["id"]

    incs_after_j2 = client.get("/api/v1/incidents", headers=op_h).json()
    assert len(incs_after_j2) == 1

    # Global Analytics overview (All Videos) must show only latest job detections (not j1 + j2 doubled)
    db = SessionLocal()
    try:
        j2_det_count = (
            db.query(AnomalyDetection)
            .filter(AnomalyDetection.video_id == vid["id"], AnomalyDetection.job_id == j2["id"])
            .count()
        )
    finally:
        db.close()

    ov_all = client.get("/api/v1/analytics/overview", headers=op_h).json()
    assert len(ov_all["score_timeline"]) == j2_det_count
    assert all(pt["threshold_used"] == pytest.approx(0.55) for pt in ov_all["score_timeline"])
