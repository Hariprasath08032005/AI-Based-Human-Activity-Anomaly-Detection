from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from backend.app.api.deps import get_client_ip, get_current_user, require_roles
from backend.app.core.config import get_settings
from backend.app.core.database import get_db
from backend.app.core.security import UserRole
from backend.app.models.camera import Video
from backend.app.models.processing import ProcessingJob
from backend.app.models.user import User
from backend.app.services.audit import record_audit_log
from backend.app.services.storage import get_storage_backend

router = APIRouter(prefix="/system", tags=["System & Privacy"])
health_router = APIRouter(tags=["Health"])


@health_router.get("/health")
def api_health_check(response: Response, db: Session = Depends(get_db)) -> Dict[str, Any]:
    settings = get_settings()
    db_ok = True
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False

    if not db_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {
            "status": "unhealthy",
            "database": "disconnected",
            "version": settings.APP_VERSION,
        }

    return {
        "status": "healthy",
        "database": "connected",
        "version": settings.APP_VERSION,
    }


@router.get("/health")
def health_check(db: Session = Depends(get_db)) -> Dict[str, Any]:
    settings = get_settings()
    db_ok = True
    try:
        db.query(func.count(Video.id)).scalar()
    except Exception:
        db_ok = False

    return {
        "status": "healthy" if db_ok else "degraded",
        "database": "connected" if db_ok else "error",
        "storage_backend": settings.STORAGE_BACKEND,
        "celery_mode": "eager" if settings.CELERY_TASK_ALWAYS_EAGER else "redis_worker",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/queue-status")
def get_queue_status(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.ADMIN, UserRole.OPERATOR)),
) -> Dict[str, Any]:
    counts = dict(
        db.query(ProcessingJob.status, func.count(ProcessingJob.id))
        .group_by(ProcessingJob.status)
        .all()
    )
    recent_jobs = (
        db.query(ProcessingJob)
        .order_by(ProcessingJob.created_at.desc(), ProcessingJob.id.desc())
        .limit(15)
        .all()
    )
    return {
        "counts": {
            "pending": counts.get("pending", 0),
            "running": counts.get("running", 0),
            "completed": counts.get("completed", 0),
            "failed": counts.get("failed", 0),
        },
        "recent_jobs": [
            {
                "id": j.id,
                "video_id": j.video_id,
                "status": j.status,
                "progress_pct": j.progress_pct,
                "current_stage": j.current_stage,
                "inference_mode": j.inference_mode,
                "avg_latency_ms": j.avg_latency_ms,
                "error_message": j.error_message,
                "created_at": j.created_at.isoformat(),
            }
            for j in recent_jobs
        ],
    }


@router.get("/privacy")
def get_privacy_notice(
    _: User = Depends(get_current_user),
) -> Dict[str, Any]:
    settings = get_settings()
    return {
        "facial_recognition_enabled": False,
        "persistent_identity_tracking": False,
        "roi_masking_supported": True,
        "default_retention_days": settings.DEFAULT_RETENTION_DAYS,
        "notice": (
            "This platform strictly avoids facial recognition, biometric identification, "
            "and persistent cross-video person identity tracking. ByteTrack assigns ephemeral "
            "track IDs within single video sessions solely for motion feature extraction. "
            "Videos are automatically scheduled for deletion after each camera's retention period."
        ),
    }


@router.post("/retention-cleanup")
def run_retention_cleanup(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN)),
) -> Dict[str, int]:
    storage = get_storage_backend()
    now = datetime.now(timezone.utc)
    expired = (
        db.query(Video)
        .filter(Video.expires_at != None, Video.expires_at < now)  # noqa: E711
        .all()
    )
    deleted = 0
    for vid in expired:
        storage.delete(vid.storage_key)
        db.delete(vid)
        deleted += 1
    db.commit()

    record_audit_log(
        db,
        user_id=current_user.id,
        action="retention_cleanup_executed",
        resource_type="system",
        details={"deleted_videos": deleted},
        ip_address=get_client_ip(request),
    )
    return {"deleted_videos": deleted}
