from __future__ import annotations

from datetime import datetime, timezone

from backend.app.core.database import SessionLocal
from backend.app.models.camera import Video
from backend.app.services.pipeline import run_video_processing_pipeline
from backend.app.services.storage import get_storage_backend
from backend.app.workers.celery_app import celery_app


@celery_app.task(name="process_video_task", bind=True)
def process_video_task(self, video_id: int, job_id: int) -> dict[str, int | str]:
    db = SessionLocal()
    try:
        run_video_processing_pipeline(db, video_id=video_id, job_id=job_id)
        return {"video_id": video_id, "job_id": job_id, "status": "done"}
    finally:
        db.close()


@celery_app.task(name="retention_cleanup_task")
def retention_cleanup_task() -> dict[str, int]:
    """Delete expired videos and associated storage objects per camera retention policy."""
    db = SessionLocal()
    storage = get_storage_backend()
    deleted_count = 0
    try:
        now = datetime.now(timezone.utc)
        expired_videos = (
            db.query(Video)
            .filter(Video.expires_at != None, Video.expires_at < now)  # noqa: E711
            .all()
        )
        for vid in expired_videos:
            storage.delete(vid.storage_key)
            db.delete(vid)
            deleted_count += 1
        db.commit()
        return {"deleted_videos": deleted_count}
    finally:
        db.close()
