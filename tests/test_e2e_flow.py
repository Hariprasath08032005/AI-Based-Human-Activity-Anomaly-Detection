from __future__ import annotations

from pathlib import Path
import tempfile

from fastapi.testclient import TestClient

from tests.conftest import login_token
from training.generate_sample_video import generate_anomaly_test_video, generate_normal_video
from training.train_autoencoder import train_autoencoder


def test_full_end_to_end_workflow(client: TestClient):
    """End-to-end test:
    1. User login (admin & operator)
    2. Train & register model checkpoint
    3. Video upload
    4. Video processing
    5. Anomaly detection
    6. Incident creation
    7. Incident review
    8. Dashboard & analytics update
    """
    admin_tok = login_token(client, "admin_user", "AdminPass123!")
    op_tok = login_token(client, "operator_user", "OperatorPass123!")
    admin_headers = {"Authorization": f"Bearer {admin_tok}"}
    op_headers = {"Authorization": f"Bearer {op_tok}"}

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        norm_vid = generate_normal_video(tmp / "normal.mp4", fps=8.0, seconds=3.0)
        summary = train_autoencoder([norm_vid], tmp / "models", epochs=15, batch_size=8)

        # Register trained checkpoint via API
        with open(summary["checkpoint_path"], "rb") as mf:
            reg_model = client.post(
                "/api/v1/models/upload-checkpoint",
                headers=admin_headers,
                data={
                    "name": "E2E ConvAutoencoder",
                    "version": "1.0.0",
                    "architecture": "conv_autoencoder",
                    "training_dataset": "normal.mp4",
                    "activate": "true",
                },
                files={"file": ("conv_ae.pt", mf, "application/octet-stream")},
            )
        assert reg_model.status_code == 201

        cam = client.post(
            "/api/v1/cameras",
            headers=op_headers,
            json={
                "name": "CAM-E2E",
                "anomaly_threshold": 0.45,
                "adaptive_threshold_enabled": False,
                "min_anomaly_duration_sec": 0.4,
                "target_fps": 8.0,
                "resolution_width": 640,
                "resolution_height": 360,
            },
        ).json()

        anom_vid, _ = generate_anomaly_test_video(
            tmp / "anom.mp4", tmp / "gt.json", fps=8.0, seconds=6.0
        )
        with open(anom_vid, "rb") as vf:
            up = client.post(
                "/api/v1/videos/upload",
                headers=op_headers,
                data={"camera_id": str(cam["id"]), "process_immediately": "false"},
                files={"file": ("anom.mp4", vf, "video/mp4")},
            )
        assert up.status_code == 201
        vid_id = up.json()["id"]

    # Process video using trained checkpoint
    proc = client.post(f"/api/v1/videos/{vid_id}/process?sync=true", headers=op_headers)
    assert proc.status_code == 200
    job = proc.json()
    assert job["status"] == "completed"
    assert job["inference_mode"] == "trained"

    # Detections persisted
    dets = client.get(f"/api/v1/videos/{vid_id}/detections", headers=op_headers).json()
    assert len(dets) > 5

    # Incidents created
    incidents = client.get("/api/v1/incidents", headers=op_headers).json()
    assert len(incidents) >= 1
    inc_id = incidents[0]["id"]

    # Review incident
    rev = client.post(
        f"/api/v1/incidents/{inc_id}/review",
        headers=op_headers,
        json={"decision": "true_alert", "notes": "E2E verified anomaly"},
    )
    assert rev.status_code == 200

    # Dashboard & Analytics updated
    dash = client.get("/api/v1/analytics/dashboard", headers=op_headers).json()
    assert dash["total_cameras"] >= 1
    assert dash["videos_processed"] >= 1
    assert dash["total_incidents"] >= 1
    assert dash["true_alerts"] >= 1
    assert dash["active_model_status"] == "ready"

    overview = client.get("/api/v1/analytics/overview", headers=op_headers).json()
    assert overview["false_alarm_stats"]["true_alerts"] >= 1
    assert len(overview["score_timeline"]) > 0
