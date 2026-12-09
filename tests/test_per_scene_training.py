from __future__ import annotations

from pathlib import Path
import tempfile

from fastapi.testclient import TestClient

from ai_engine.features import FeatureExtractor
from ai_engine.pose import PoseExtractor
from ai_engine.tracker import ByteTrackTracker
from backend.app.core.database import SessionLocal
from backend.app.models.processing import ModelVersion
from tests.conftest import login_token
from training.generate_sample_video import generate_anomaly_test_video, generate_normal_video


def test_optical_flow_and_pose_and_tracker_reset():
    import numpy as np

    extractor = FeatureExtractor(input_size=64, include_flow_channel=True)
    f1 = np.zeros((180, 320, 3), dtype=np.uint8)
    f2 = np.zeros((180, 320, 3), dtype=np.uint8)
    f2[60:120, 100:140] = 255

    ff1 = extractor.extract(f1, [], 0, 0.0)
    ff2 = extractor.extract(f2, [], 1, 0.2)
    assert ff1.model_input_tensor.shape == (4, 64, 64)
    assert ff2.global_flow_max >= ff1.global_flow_max

    tracker = ByteTrackTracker()
    tracker.reset()
    pose = PoseExtractor(enabled=True, model_path="nonexistent_pose_weights.pt")
    assert pose.is_available is False
    assert pose.extract(f2) == []


def test_per_scene_normal_only_training_and_validation(client: TestClient):
    admin_tok = login_token(client, "admin_user", "AdminPass123!")
    op_tok = login_token(client, "operator_user", "OperatorPass123!")
    analyst_tok = login_token(client, "analyst_user", "AnalystPass123!")
    admin_headers = {"Authorization": f"Bearer {admin_tok}"}
    op_headers = {"Authorization": f"Bearer {op_tok}"}
    analyst_headers = {"Authorization": f"Bearer {analyst_tok}"}

    cam = client.post(
        "/api/v1/cameras",
        headers=op_headers,
        json={
            "name": "CAM-SCENE-TRAIN",
            "anomaly_threshold": 0.45,
            "adaptive_threshold_enabled": False,
            "min_anomaly_duration_sec": 0.4,
            "target_fps": 8.0,
            "resolution_width": 640,
            "resolution_height": 360,
        },
    ).json()

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        norm_vid = generate_normal_video(tmp / "normal.mp4", fps=8.0, seconds=2.5)
        anom_vid, _ = generate_anomaly_test_video(
            tmp / "anom.mp4", tmp / "gt.json", fps=8.0, seconds=6.0
        )

        with open(norm_vid, "rb") as f1:
            up_norm = client.post(
                "/api/v1/videos/upload",
                headers=op_headers,
                data={"camera_id": str(cam["id"]), "process_immediately": "false"},
                files={"file": ("normal.mp4", f1, "video/mp4")},
            ).json()

        with open(anom_vid, "rb") as f2:
            up_anom = client.post(
                "/api/v1/videos/upload",
                headers=op_headers,
                data={"camera_id": str(cam["id"]), "process_immediately": "false"},
                files={"file": ("anom.mp4", f2, "video/mp4")},
            ).json()

    # Process anomalous video so it creates an unreviewed incident
    client.post(f"/api/v1/videos/{up_anom['id']}/process?sync=true", headers=op_headers)

    # Analyst cannot start training
    assert (
        client.post(
            "/api/v1/models/train",
            headers=analyst_headers,
            json={"camera_id": cam["id"], "video_ids": [up_norm["id"]]},
        ).status_code
        == 403
    )

    # Training on video with unreviewed incident must be rejected (normal-only guard)
    bad_train = client.post(
        "/api/v1/models/train?sync=true",
        headers=admin_headers,
        json={"camera_id": cam["id"], "video_ids": [up_anom["id"]]},
    )
    assert bad_train.status_code == 400

    # Concurrent training guard: insert an in-progress training row for this camera
    db = SessionLocal()
    try:
        in_prog = ModelVersion(
            name="Concurrent Guard",
            camera_id=cam["id"],
            version="0.9",
            status="training",
            is_active=False,
        )
        db.add(in_prog)
        db.commit()
        in_prog_id = in_prog.id
    finally:
        db.close()

    conflict = client.post(
        "/api/v1/models/train?sync=true",
        headers=admin_headers,
        json={"camera_id": cam["id"], "video_ids": [up_norm["id"]]},
    )
    assert conflict.status_code == 409

    # Clear guard row and run real normal-only per-scene training
    db = SessionLocal()
    try:
        row = db.query(ModelVersion).filter(ModelVersion.id == in_prog_id).one()
        db.delete(row)
        db.commit()
    finally:
        db.close()

    ok_train = client.post(
        "/api/v1/models/train?sync=true",
        headers=admin_headers,
        json={
            "camera_id": cam["id"],
            "video_ids": [up_norm["id"]],
            "name": "Gate Scene AE",
            "version": "1.0.0",
            "epochs": 6,
        },
    )
    assert ok_train.status_code == 202, ok_train.text
    model_data = ok_train.json()
    assert model_data["status"] == "ready"
    assert model_data["is_active"] is True
    assert model_data["camera_id"] == cam["id"]
    assert model_data["metrics"]["train_frames"] > 0

    # Process normal video using the newly trained per-scene model
    proc_norm = client.post(
        f"/api/v1/videos/{up_norm['id']}/process?sync=true", headers=op_headers
    )
    assert proc_norm.status_code == 200
    job = proc_norm.json()
    assert job["status"] == "completed"
    assert job["inference_mode"] == "trained"
    assert job["model_version_id"] == model_data["id"]

    # Missing checkpoint for active ready model must fail safely (not fabricate fake scores)
    missing_model = client.post(
        "/api/v1/models",
        headers=admin_headers,
        json={
            "name": "Broken Model",
            "camera_id": cam["id"],
            "version": "9.9.9",
            "checkpoint_key": "models/does_not_exist.pt",
            "status": "ready",
            "is_active": True,
        },
    )
    assert missing_model.status_code == 201
    proc_fail = client.post(
        f"/api/v1/videos/{up_norm['id']}/process?sync=true", headers=op_headers
    )
    assert proc_fail.status_code == 200
    assert proc_fail.json()["status"] == "failed"
    assert "missing from storage" in (proc_fail.json()["error_message"] or "")
