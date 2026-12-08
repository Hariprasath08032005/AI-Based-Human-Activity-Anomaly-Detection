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
