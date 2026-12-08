from __future__ import annotations

from pathlib import Path
import tempfile

from fastapi.testclient import TestClient

from tests.conftest import login_token
from training.generate_sample_video import generate_anomaly_test_video


def test_incident_generation_review_alerts_and_pdf(client: TestClient):
    op_tok = login_token(client, "operator_user", "OperatorPass123!")
    headers = {"Authorization": f"Bearer {op_tok}"}

    cam = client.post(
        "/api/v1/cameras",
        headers=headers,
        json={
            "name": "CAM-INCIDENT-TEST",
            "anomaly_threshold": 0.45,
            "adaptive_threshold_enabled": False,
            "min_anomaly_duration_sec": 0.4,
            "target_fps": 8.0,
            "resolution_width": 640,
            "resolution_height": 360,
        },
    ).json()

    with tempfile.TemporaryDirectory() as tmpdir:
        anom_path, _ = generate_anomaly_test_video(
            Path(tmpdir) / "anom.mp4", Path(tmpdir) / "gt.json", fps=8.0, seconds=6.0
        )
        with open(anom_path, "rb") as f:
            up = client.post(
                "/api/v1/videos/upload",
                headers=headers,
                data={"camera_id": str(cam["id"]), "process_immediately": "false"},
                files={"file": ("anom.mp4", f, "video/mp4")},
            )
    assert up.status_code == 201
    vid_id = up.json()["id"]

    # Process synchronously so detections & incidents are immediately ready
    proc = client.post(f"/api/v1/videos/{vid_id}/process?sync=true", headers=headers)
    assert proc.status_code == 200
    assert proc.json()["status"] == "completed"

    incidents = client.get("/api/v1/incidents", headers=headers).json()
    assert len(incidents) >= 1
    inc = incidents[0]
    assert inc["status"] == "unreviewed"

    # Review incident
    rev = client.post(
        f"/api/v1/incidents/{inc['id']}/review",
        headers=headers,
        json={"decision": "true_alert", "notes": "Confirmed sprint intrusion."},
    )
    assert rev.status_code == 200
    assert rev.json()["status"] == "true_alert"

    # Acknowledge alert
    alerts = client.get("/api/v1/alerts", headers=headers).json()
    assert len(alerts) >= 1
    ack = client.post(f"/api/v1/alerts/{alerts[0]['id']}/acknowledge", headers=headers)
    assert ack.status_code == 200
    assert ack.json()["is_acknowledged"] is True

    # Download PDF report
    pdf = client.get(f"/api/v1/incidents/{inc['id']}/report/pdf", headers=headers)
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content[:4] == b"%PDF"
