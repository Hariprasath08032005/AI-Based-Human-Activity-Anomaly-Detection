from __future__ import annotations

from pathlib import Path
import tempfile

from fastapi.testclient import TestClient

from tests.conftest import login_token
from training.generate_sample_video import generate_anomaly_test_video, generate_normal_video


def test_analytics_overview_filters_validation_and_video_isolation(client: TestClient):
    op_tok = login_token(client, "operator_user", "OperatorPass123!")
    headers = {"Authorization": f"Bearer {op_tok}"}

    cam1 = client.post(
        "/api/v1/cameras",
        headers=headers,
        json={
            "name": "CAM-A1",
            "anomaly_threshold": 0.45,
            "adaptive_threshold_enabled": False,
            "min_anomaly_duration_sec": 0.4,
            "target_fps": 8.0,
            "resolution_width": 640,
            "resolution_height": 360,
        },
    ).json()
    cam2 = client.post(
        "/api/v1/cameras",
        headers=headers,
        json={
            "name": "CAM-A2",
            "anomaly_threshold": 0.85,
            "adaptive_threshold_enabled": False,
            "min_anomaly_duration_sec": 0.4,
            "target_fps": 8.0,
            "resolution_width": 640,
            "resolution_height": 360,
        },
    ).json()

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        anom_vid, _ = generate_anomaly_test_video(
            tmp / "anom.mp4", tmp / "gt.json", fps=8.0, seconds=6.0
        )
        norm_vid = generate_normal_video(tmp / "norm.mp4", fps=8.0, seconds=2.5)

        with open(anom_vid, "rb") as f1:
            v1 = client.post(
                "/api/v1/videos/upload",
                headers=headers,
                data={"camera_id": str(cam1["id"]), "process_immediately": "false"},
                files={"file": ("anom.mp4", f1, "video/mp4")},
            ).json()

        with open(norm_vid, "rb") as f2:
            v2 = client.post(
                "/api/v1/videos/upload",
                headers=headers,
                data={"camera_id": str(cam2["id"]), "process_immediately": "false"},
                files={"file": ("norm.mp4", f2, "video/mp4")},
            ).json()

    client.post(f"/api/v1/videos/{v1['id']}/process?sync=true", headers=headers)
    client.post(f"/api/v1/videos/{v2['id']}/process?sync=true", headers=headers)

    # 1. Unfiltered global overview
    global_ov = client.get("/api/v1/analytics/overview", headers=headers)
    assert global_ov.status_code == 200
    g = global_ov.json()
    assert len(g["camera_distribution"]) == 2
    vids_in_global = {p["video_id"] for p in g["score_timeline"]}
    assert vids_in_global == {v1["id"], v2["id"]}
    assert g["false_alarm_stats"]["total_incidents"] >= 1

    # 2. Camera-filtered overview (cam2 has 0 incidents -> empty heatmap)
    cam2_ov = client.get(
        "/api/v1/analytics/overview",
        headers=headers,
        params={"camera_id": cam2["id"]},
    )
    assert cam2_ov.status_code == 200
    c2 = cam2_ov.json()
    assert len(c2["camera_distribution"]) == 1
    assert c2["camera_distribution"][0]["camera_id"] == cam2["id"]
    assert {p["video_id"] for p in c2["score_timeline"]} == {v2["id"]}
    assert c2["false_alarm_stats"]["total_incidents"] == 0
    assert sum(sum(r) for r in c2["spatial_heatmap_grid"]) == 0.0

    # 3. Video-filtered overview returns only that video's chronological detections
    v1_ov = client.get(
        "/api/v1/analytics/overview",
        headers=headers,
        params={"camera_id": cam1["id"], "video_id": v1["id"]},
    )
    assert v1_ov.status_code == 200
    d1 = v1_ov.json()
    assert {p["video_id"] for p in d1["score_timeline"]} == {v1["id"]}
    timestamps = [p["timestamp_sec"] for p in d1["score_timeline"]]
    assert timestamps == sorted(timestamps)

    # 4. Invalid IDs return 404
    assert (
        client.get(
            "/api/v1/analytics/overview", headers=headers, params={"camera_id": 999999}
        ).status_code
        == 404
    )
    assert (
        client.get(
            "/api/v1/analytics/overview", headers=headers, params={"video_id": 999999}
        ).status_code
        == 404
    )

    # 5. Mismatched camera_id + video_id returns 400
    mismatch = client.get(
        "/api/v1/analytics/overview",
        headers=headers,
        params={"camera_id": cam1["id"], "video_id": v2["id"]},
    )
    assert mismatch.status_code == 400
