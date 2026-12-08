from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.api.deps import get_current_user
from backend.app.core.database import get_db
from backend.app.models.camera import Camera, Video
from backend.app.models.incident import AnomalyDetection, Incident, Notification
from backend.app.models.processing import ModelVersion
from backend.app.models.user import User
from backend.app.schemas.analytics import AnalyticsOverview, DashboardSummary

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get("/dashboard", response_model=DashboardSummary)
def get_dashboard_summary(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> DashboardSummary:
    total_cameras = db.query(func.count(Camera.id)).scalar() or 0
    active_cameras = (
        db.query(func.count(Camera.id)).filter(Camera.is_active == True).scalar() or 0  # noqa: E712
    )
    videos_processed = (
        db.query(func.count(Video.id)).filter(Video.status == "completed").scalar() or 0
    )
    total_incidents = db.query(func.count(Incident.id)).scalar() or 0
    unreviewed_incidents = (
        db.query(func.count(Incident.id)).filter(Incident.status == "unreviewed").scalar() or 0
    )
    true_alerts = (
        db.query(func.count(Incident.id)).filter(Incident.status == "true_alert").scalar() or 0
    )
    false_alarms = (
        db.query(func.count(Incident.id)).filter(Incident.status == "false_alarm").scalar() or 0
    )

    active_model = (
        db.query(ModelVersion)
        .filter(ModelVersion.is_active == True)  # noqa: E712
        .order_by(ModelVersion.id.desc())
        .first()
    )
    active_model_status = active_model.status if active_model else "not_trained"

    recent_notifs = (
        db.query(Notification)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(8)
        .all()
    )
    recent_alerts = [
        {
            "id": n.id,
            "incident_id": n.incident_id,
            "severity": n.severity,
            "title": n.title,
            "message": n.message,
            "is_acknowledged": n.is_acknowledged,
            "created_at": n.created_at.isoformat(),
        }
        for n in recent_notifs
    ]

    # Recent frame score trend across latest detections
    recent_dets = (
        db.query(AnomalyDetection)
        .order_by(AnomalyDetection.id.desc())
        .limit(60)
        .all()
    )
    recent_dets.reverse()
    anomaly_trends = [
        {
            "label": f"#{d.video_id}@{d.timestamp_sec:.1f}s",
            "frame_score": d.frame_score,
            "smoothed_score": d.smoothed_score,
            "threshold": d.threshold_used,
        }
        for d in recent_dets
    ]

    return DashboardSummary(
        total_cameras=total_cameras,
        active_cameras=active_cameras,
        videos_processed=videos_processed,
        total_incidents=total_incidents,
        unreviewed_incidents=unreviewed_incidents,
        true_alerts=true_alerts,
        false_alarms=false_alarms,
        active_model_status=active_model_status,
        recent_alerts=recent_alerts,
        anomaly_trends=anomaly_trends,
    )


@router.get("/overview", response_model=AnalyticsOverview)
def get_analytics_overview(
    camera_id: Optional[int] = Query(default=None),
    video_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> AnalyticsOverview:
    # 1. Camera-wise incident distribution
    cameras = {c.id: c for c in db.query(Camera).all()}
    inc_q = db.query(Incident)
    if camera_id is not None:
        inc_q = inc_q.filter(Incident.camera_id == camera_id)
    incidents = inc_q.all()

    cam_counts: Dict[int, Dict[str, Any]] = {}
    for cid, cam in cameras.items():
        cam_counts[cid] = {
            "camera_id": cid,
            "camera_name": cam.name,
            "total": 0,
            "true_alerts": 0,
            "false_alarms": 0,
            "unreviewed": 0,
        }

    hour_buckets: Dict[int, int] = defaultdict(int)
    grid = [[0.0 for _ in range(12)] for _ in range(8)]

    for inc in incidents:
        entry = cam_counts.setdefault(
            inc.camera_id,
            {
                "camera_id": inc.camera_id,
                "camera_name": f"Camera {inc.camera_id}",
                "total": 0,
                "true_alerts": 0,
                "false_alarms": 0,
                "unreviewed": 0,
            },
        )
        entry["total"] += 1
        if inc.status == "true_alert":
            entry["true_alerts"] += 1
        elif inc.status == "false_alarm":
            entry["false_alarms"] += 1
        else:
            entry["unreviewed"] += 1

        if inc.created_at:
            hour_buckets[inc.created_at.hour] += 1

        # Spatial heatmap aggregation from real bounding boxes
        bbox = inc.bounding_box
        cam = cameras.get(inc.camera_id)
        if bbox and cam and all(k in bbox for k in ("x1", "y1", "x2", "y2")):
            cx = 0.5 * (float(bbox["x1"]) + float(bbox["x2"])) / max(cam.resolution_width, 1)
            cy = 0.5 * (float(bbox["y1"]) + float(bbox["y2"])) / max(cam.resolution_height, 1)
            gx = min(11, max(0, int(cx * 12)))
            gy = min(7, max(0, int(cy * 8)))
            grid[gy][gx] += 1.0

    peak_hours = [{"hour": f"{h:02d}:00", "incidents": hour_buckets[h]} for h in range(24)]

    total_reviewed = sum(1 for i in incidents if i.status in {"true_alert", "false_alarm"})
    total_false = sum(1 for i in incidents if i.status == "false_alarm")
    total_true = sum(1 for i in incidents if i.status == "true_alert")
    false_alarm_rate = round((total_false / total_reviewed) * 100.0, 2) if total_reviewed > 0 else 0.0

    # Score timeline
    det_q = db.query(AnomalyDetection)
    if video_id is not None:
        det_q = det_q.filter(AnomalyDetection.video_id == video_id)
    elif camera_id is not None:
        det_q = det_q.filter(AnomalyDetection.camera_id == camera_id)
    dets = det_q.order_by(AnomalyDetection.id.desc()).limit(120).all()
    dets.reverse()
    score_timeline = [
        {
            "timestamp_sec": d.timestamp_sec,
            "video_id": d.video_id,
            "frame_score": d.frame_score,
            "smoothed_score": d.smoothed_score,
            "threshold_used": d.threshold_used,
            "person_count": d.person_count,
        }
        for d in dets
    ]

    active_model = (
        db.query(ModelVersion)
        .filter(ModelVersion.is_active == True)  # noqa: E712
        .order_by(ModelVersion.id.desc())
        .first()
    )
    model_metrics = {
        "model_name": active_model.name if active_model else "None",
        "version": active_model.version if active_model else "N/A",
        "status": active_model.status if active_model else "not_trained",
        "metrics": active_model.metrics if (active_model and active_model.metrics) else {},
    }

    return AnalyticsOverview(
        camera_distribution=list(cam_counts.values()),
        peak_hours=peak_hours,
        false_alarm_stats={
            "total_incidents": len(incidents),
            "reviewed": total_reviewed,
            "true_alerts": total_true,
            "false_alarms": total_false,
            "false_alarm_rate_pct": false_alarm_rate,
        },
        score_timeline=score_timeline,
        spatial_heatmap_grid=grid,
        model_metrics=model_metrics,
    )
