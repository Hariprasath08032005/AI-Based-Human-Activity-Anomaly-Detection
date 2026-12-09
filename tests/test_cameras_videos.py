from __future__ import annotations

from pathlib import Path
import tempfile

from fastapi.testclient import TestClient

from tests.conftest import login_token
from training.generate_sample_video import generate_normal_video


def test_camera_crud_and_video_upload_validation(client: TestClient):
    op_tok = login_token(client, "operator_user", "OperatorPass123!")
    headers = {"Authorization": f"Bearer {op_tok}"}

    cam_resp = client.post(
        "/api/v1/cameras",
        headers=headers,
        json={
            "name": "CAM-CORRIDOR",
            "location_group": "Building B",
            "target_fps": 5.0,
            "resolution_width": 320,
            "resolution_height": 180,
            "roi_polygons": [[[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]],
        },
    )
    assert cam_resp.status_code == 201
    cam_id = cam_resp.json()["id"]

    # Reject unsupported file extension
    bad_ext = client.post(
        "/api/v1/videos/upload",
        headers=headers,
        data={"camera_id": str(cam_id), "process_immediately": "false"},
        files={"file": ("malware.exe", b"not a video", "application/octet-stream")},
    )
    assert bad_ext.status_code == 400

    # Reject corrupted MP4 bytes gracefully
    corrupt_mp4 = client.post(
        "/api/v1/videos/upload",
        headers=headers,
        data={"camera_id": str(cam_id), "process_immediately": "false"},
        files={"file": ("corrupt.mp4", b"corrupted bytes here", "video/mp4")},
    )
    assert corrupt_mp4.status_code == 400

    # Upload genuine valid MP4 video
    with tempfile.TemporaryDirectory() as tmpdir:
        sample_path = generate_normal_video(Path(tmpdir) / "norm.mp4", fps=8.0, seconds=2.0)
        with open(sample_path, "rb") as f:
            ok_upload = client.post(
                "/api/v1/videos/upload",
                headers=headers,
                data={"camera_id": str(cam_id), "process_immediately": "false"},
                files={"file": ("norm.mp4", f, "video/mp4")},
            )
    assert ok_upload.status_code == 201, ok_upload.text
    vid = ok_upload.json()
    assert vid["width"] == 640
    assert vid["height"] == 360
    assert vid["frame_count"] >= 15
    assert vid["status"] == "uploaded"

    # Stream video back (full and HTTP Range request for browser <video> playback)
    stream = client.get(f"/api/v1/videos/{vid['id']}/stream", headers=headers)
    assert stream.status_code == 200
    assert len(stream.content) > 500
    assert stream.headers.get("accept-ranges") == "bytes"

    partial = client.get(
        f"/api/v1/videos/{vid['id']}/stream",
        headers={**headers, "Range": "bytes=0-255"},
    )
    assert partial.status_code == 206
    assert len(partial.content) == 256
    assert partial.headers.get("content-range", "").startswith("bytes 0-255/")


def test_camera_rtsp_credential_masking_roi_and_stream_probe(
    client: TestClient, monkeypatch
):
    import numpy as np
    from ai_engine.inference import AnomalyInferencePipeline
    import backend.app.api.v1.cameras as cameras_api

    admin_tok = login_token(client, "admin_user", "AdminPass123!")
    op_tok = login_token(client, "operator_user", "OperatorPass123!")
    analyst_tok = login_token(client, "analyst_user", "AnalystPass123!")
    admin_headers = {"Authorization": f"Bearer {admin_tok}"}
    op_headers = {"Authorization": f"Bearer {op_tok}"}
    analyst_headers = {"Authorization": f"Bearer {analyst_tok}"}

    # Analyst cannot create or test camera stream
    assert (
        client.post(
            "/api/v1/cameras", headers=analyst_headers, json={"name": "CAM-DENY"}
        ).status_code
        == 403
    )

    # Invalid RTSP config (missing URL, bad scheme, invalid ROI)
    assert (
        client.post(
            "/api/v1/cameras",
            headers=op_headers,
            json={"name": "CAM-BAD-1", "source_type": "rtsp"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/cameras",
            headers=op_headers,
            json={
                "name": "CAM-BAD-2",
                "source_type": "rtsp",
                "rtsp_url": "ftp://invalid/stream",
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/cameras",
            headers=op_headers,
            json={
                "name": "CAM-BAD-ROI",
                "roi_polygons": [[[0.1, 0.1], [0.5, 0.5]]],  # < 3 points
            },
        ).status_code
        == 422
    )

    # Valid RTSP camera with embedded credentials -> credentials MUST be masked
    secret_url = "rtsp://camadmin:SuperSecret99@192.0.2.10:554/live"
    rtsp_cam = client.post(
        "/api/v1/cameras",
        headers=op_headers,
        json={
            "name": "CAM-RTSP-GATE",
            "location_group": "South Gate",
            "source_type": "rtsp",
            "rtsp_url": secret_url,
            "roi_polygons": [[[0.25, 0.25], [0.75, 0.25], [0.75, 0.75], [0.25, 0.75]]],
        },
    )
    assert rtsp_cam.status_code == 201, rtsp_cam.text
    cam_body = rtsp_cam.json()
    assert "SuperSecret99" not in str(cam_body)
    assert cam_body["has_rtsp_url"] is True
    assert cam_body["rtsp_url_masked"] == "rtsp://***:***@192.0.2.10:554/live"

    # Location grouping filter
    grouped = client.get(
        "/api/v1/cameras",
        headers=analyst_headers,
        params={"location_group": "South Gate"},
    ).json()
    assert len(grouped) == 1
    assert grouped[0]["name"] == "CAM-RTSP-GATE"

    # Stream probe without real camera (mock probe to avoid network wait)
    monkeypatch.setattr(
        cameras_api,
        "probe_rtsp_stream",
        lambda _url: (False, "Unable to open live RTSP/ONVIF stream."),
    )
    probe_resp = client.post(
        f"/api/v1/cameras/{cam_body['id']}/test-stream", headers=op_headers
    )
    assert probe_resp.status_code == 200
    assert probe_resp.json()["reachable"] is False
    assert probe_resp.json()["status"] == "unreachable"
    assert "SuperSecret99" not in probe_resp.text

    # Disable camera and verify audit logs do not leak credentials
    upd = client.patch(
        f"/api/v1/cameras/{cam_body['id']}",
        headers=op_headers,
        json={"is_active": False},
    )
    assert upd.status_code == 200
    assert upd.json()["is_active"] is False
    assert upd.json()["has_rtsp_url"] is True

    logs = client.get("/api/v1/users/audit-logs", headers=admin_headers).json()
    assert "SuperSecret99" not in str(logs)

    # Verify ROI masking zeroes pixels outside polygon in AI pipeline
    frame = np.full((100, 100, 3), 255, dtype=np.uint8)
    masked = AnomalyInferencePipeline._apply_roi_mask(frame, cam_body["roi_polygons"])
    assert int(masked[5, 5].sum()) == 0       # outside ROI
    assert int(masked[50, 50].sum()) > 0     # inside ROI
