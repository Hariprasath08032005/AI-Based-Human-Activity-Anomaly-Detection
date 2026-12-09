from __future__ import annotations

from pathlib import Path
import tempfile

from fastapi.testclient import TestClient

from backend.app.core.database import SessionLocal
from backend.app.models.incident import AnomalyDetection, IncidentFeedback
from tests.conftest import login_token
from training.generate_sample_video import generate_anomaly_test_video


def test_incident_generation_review_alerts_and_pdf(client: TestClient):
    op_tok = login_token(client, "operator_user", "OperatorPass123!")
    analyst_tok = login_token(client, "analyst_user", "AnalystPass123!")
    headers = {"Authorization": f"Bearer {op_tok}"}
    analyst_headers = {"Authorization": f"Bearer {analyst_tok}"}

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

    orig_peak_score = inc["peak_score"]
    orig_threshold = inc["threshold_used"]
    orig_clip = inc["clip_storage_key"]

    db = SessionLocal()
    try:
        det_count_before = (
            db.query(AnomalyDetection).filter(AnomalyDetection.video_id == vid_id).count()
        )
    finally:
        db.close()

    # Unauthorized & invalid requests
    unauth = client.post(f"/api/v1/incidents/{inc['id']}/review", json={"decision": "true_alert"})
    assert unauth.status_code == 401

    analyst_forbidden = client.post(
        f"/api/v1/incidents/{inc['id']}/review",
        headers=analyst_headers,
        json={"decision": "true_alert"},
    )
    assert analyst_forbidden.status_code == 403

    invalid_inc = client.post(
        "/api/v1/incidents/999999/review",
        headers=headers,
        json={"decision": "true_alert"},
    )
    assert invalid_inc.status_code == 404

    invalid_decision = client.post(
        f"/api/v1/incidents/{inc['id']}/review",
        headers=headers,
        json={"decision": "maybe"},
    )
    assert invalid_decision.status_code == 422

    # Review incident as true_alert
    rev_true = client.post(
        f"/api/v1/incidents/{inc['id']}/review",
        headers=headers,
        json={"decision": "true_alert", "notes": "Confirmed sprint intrusion."},
    )
    assert rev_true.status_code == 200
    body_true = rev_true.json()
    assert body_true["status"] == "true_alert"
    assert body_true["reviewed_by_username"] == "operator_user"
    assert body_true["reviewed_at"] is not None
    assert len(body_true["feedback_items"]) == 1
    assert body_true["feedback_items"][0]["reviewer_username"] == "operator_user"

    # Update review to false_alarm and verify persistence + preservation of scores/detections/clips
    rev_false = client.post(
        f"/api/v1/incidents/{inc['id']}/review",
        headers=headers,
        json={
            "decision": "false_alarm",
            "notes": "Reclassified as false alarm.",
            "suggested_threshold": 0.75,
        },
    )
    assert rev_false.status_code == 200
    body_false = rev_false.json()
    assert body_false["status"] == "false_alarm"
    assert body_false["peak_score"] == orig_peak_score
    assert body_false["threshold_used"] == orig_threshold
    assert body_false["clip_storage_key"] == orig_clip
    assert len(body_false["feedback_items"]) == 2

    db = SessionLocal()
    try:
        det_count_after = (
            db.query(AnomalyDetection).filter(AnomalyDetection.video_id == vid_id).count()
        )
        fb_rows = (
            db.query(IncidentFeedback)
            .filter(IncidentFeedback.incident_id == inc["id"])
            .all()
        )
        assert det_count_after == det_count_before
        assert [f.decision for f in fb_rows] == ["true_alert", "false_alarm"]
    finally:
        db.close()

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


def test_alerts_dedup_external_providers_clips_and_search(
    client: TestClient, monkeypatch
):
    from datetime import datetime, timedelta, timezone
    import cv2
    from backend.app.core.config import get_settings
    from backend.app.services.alerts import dispatch_external_alerts
    from backend.app.services.clip_extractor import extract_incident_clip_and_thumbnail
    from backend.app.services.storage import LocalStorageBackend

    op_tok = login_token(client, "operator_user", "OperatorPass123!")
    headers = {"Authorization": f"Bearer {op_tok}"}

    # 1. Provider disabled mode does not claim delivery
    monkeypatch.setenv("ALERT_DISPATCH_MODE", "disabled")
    get_settings.cache_clear()
    res_disabled = dispatch_external_alerts({"incident_id": 1, "camera_name": "CAM", "severity": "high", "peak_score": 0.9})
    assert res_disabled[0].status == "disabled"

    # 2. Provider dev-log mode logs sanitized attempt
    monkeypatch.setenv("ALERT_DISPATCH_MODE", "log")
    get_settings.cache_clear()
    res_log = dispatch_external_alerts({"incident_id": 1, "camera_name": "CAM", "severity": "high", "peak_score": 0.9})
    assert res_log[0].status == "logged_dev_only"

    # 3. Provider failure in live mode does not raise or block processing
    monkeypatch.setenv("ALERT_DISPATCH_MODE", "live")
    monkeypatch.setenv("ALERT_EMAIL_ENABLED", "True")
    monkeypatch.setenv("ALERT_SMS_ENABLED", "True")
    monkeypatch.setenv("SMS_WEBHOOK_URL", "http://127.0.0.1:9/unreachable")
    get_settings.cache_clear()
    res_fail = dispatch_external_alerts({"incident_id": 1, "camera_name": "CAM", "severity": "high", "peak_score": 0.9})
    assert all(r.status == "failed" for r in res_fail)

    # Restore disabled for video processing
    monkeypatch.setenv("ALERT_DISPATCH_MODE", "disabled")
    get_settings.cache_clear()

    cam = client.post(
        "/api/v1/cameras",
        headers=headers,
        json={
            "name": "CAM-DEDUP-CLIP",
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
        anom_path, _ = generate_anomaly_test_video(
            tmp / "anom.mp4", tmp / "gt.json", fps=8.0, seconds=6.0
        )

        # 4. Clip extraction window + distinct keys + safe failure handling
        storage = LocalStorageBackend(tmp / "clip_store")
        c1, t1, err1 = extract_incident_clip_and_thumbnail(
            video_path=anom_path,
            storage=storage,
            camera_id=1,
            video_id=10,
            incident_idx=1,
            job_id=1,
            start_sec=0.5,
            end_sec=1.5,
            pre_buffer_sec=2.0,  # clamps safely at 0.0s
            post_buffer_sec=1.0,
        )
        c2, t2, err2 = extract_incident_clip_and_thumbnail(
            video_path=anom_path,
            storage=storage,
            camera_id=1,
            video_id=10,
            incident_idx=2,
            job_id=1,
            start_sec=4.5,
            end_sec=5.8,
            pre_buffer_sec=1.0,
            post_buffer_sec=3.0,  # clamps safely at video duration
        )
        assert err1 is None and err2 is None
        assert c1 != c2 and storage.exists(c1) and storage.exists(c2)
        cap_c1 = cv2.VideoCapture(str(storage.resolve_local_path(c1)))
        assert cap_c1.get(cv2.CAP_PROP_FRAME_COUNT) >= 15
        cap_c1.release()

        # Safe clip extraction failure on missing file
        bad_c, bad_t, bad_err = extract_incident_clip_and_thumbnail(
            video_path=tmp / "missing.mp4",
            storage=storage,
            camera_id=1,
            video_id=10,
            incident_idx=3,
            start_sec=1.0,
            end_sec=2.0,
        )
        assert bad_c is None and bad_err is not None

        with open(anom_path, "rb") as f:
            up = client.post(
                "/api/v1/videos/upload",
                headers=headers,
                data={"camera_id": str(cam["id"]), "process_immediately": "false"},
                files={"file": ("anom.mp4", f, "video/mp4")},
            )
    vid_id = up.json()["id"]

    # First processing run creates incident + notification + protected clip
    p1 = client.post(f"/api/v1/videos/{vid_id}/process?sync=true", headers=headers)
    assert p1.status_code == 200
    incs_1 = client.get("/api/v1/incidents", headers=headers).json()
    notifs_1 = client.get("/api/v1/alerts", headers=headers).json()
    assert len(incs_1) == 1
    assert len(notifs_1) == 1
    inc_id = incs_1[0]["id"]

    # 5. Repeated processing must NOT duplicate incidents or notifications
    p2 = client.post(f"/api/v1/videos/{vid_id}/process?sync=true", headers=headers)
    assert p2.status_code == 200
    assert len(client.get("/api/v1/incidents", headers=headers).json()) == 1
    assert len(client.get("/api/v1/alerts", headers=headers).json()) == 1

    # 6. Unauthorized users cannot access protected clips
    unauth_clip = client.get(f"/api/v1/incidents/{inc_id}/clip")
    assert unauth_clip.status_code == 401
    auth_clip = client.get(f"/api/v1/incidents/{inc_id}/clip", headers=headers)
    assert auth_clip.status_code == 200

    # 7. Search & time-range filtering
    search_hit = client.get(
        "/api/v1/incidents", headers=headers, params={"search": "CAM-DEDUP-CLIP"}
    ).json()
    assert len(search_hit) == 1
    search_miss = client.get(
        "/api/v1/incidents", headers=headers, params={"search": "NONEXISTENT_XYZ"}
    ).json()
    assert len(search_miss) == 0

    future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    range_miss = client.get(
        "/api/v1/incidents", headers=headers, params={"date_from": future}
    ).json()
    assert len(range_miss) == 0
