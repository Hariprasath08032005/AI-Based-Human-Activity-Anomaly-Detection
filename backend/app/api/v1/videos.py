from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
from typing import List, Optional
import uuid

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse, RedirectResponse, Response, StreamingResponse
from sqlalchemy.orm import Session

from backend.app.api.deps import get_client_ip, get_current_user, require_roles
from backend.app.core.config import get_settings
from backend.app.core.database import get_db
from backend.app.core.security import UserRole
from backend.app.models.camera import Camera, Video
from backend.app.models.incident import AnomalyDetection
from backend.app.models.processing import ProcessingJob
from backend.app.models.user import User
from backend.app.schemas.video import AnomalyDetectionOut, ProcessingJobOut, VideoOut
from backend.app.services.audit import record_audit_log
from backend.app.services.storage import get_storage_backend
from backend.app.services.video_ingestion import (
    VideoIngestionError,
    ensure_browser_playable_video,
    inspect_video_metadata,
)
from backend.app.workers.tasks import process_video_task

router = APIRouter(prefix="/videos", tags=["Videos & Processing"])


def _attach_latest_job(db: Session, video: Video) -> VideoOut:
    latest_job = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.video_id == video.id)
        .order_by(ProcessingJob.id.desc())
        .first()
    )
    out = VideoOut.model_validate(video)
    out.latest_job = ProcessingJobOut.model_validate(latest_job) if latest_job else None
    return out


@router.get("", response_model=List[VideoOut])
def list_videos(
    camera_id: Optional[int] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> List[VideoOut]:
    q = db.query(Video)
    if camera_id is not None:
        q = q.filter(Video.camera_id == camera_id)
    if status_filter:
        q = q.filter(Video.status == status_filter)
    videos = q.order_by(Video.created_at.desc(), Video.id.desc()).all()
    return [_attach_latest_job(db, v) for v in videos]


@router.get("/{video_id}", response_model=VideoOut)
def get_video(
    video_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> VideoOut:
    video = db.query(Video).filter(Video.id == video_id).first()
    if not video:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video not found.")
    return _attach_latest_job(db, video)


@router.post("/upload", response_model=VideoOut, status_code=status.HTTP_201_CREATED)
async def upload_video(
    request: Request,
    background_tasks: BackgroundTasks,
    camera_id: int = Form(...),
    file: UploadFile = File(...),
    process_immediately: bool = Form(default=True),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.OPERATOR, UserRole.ANALYST)),
) -> VideoOut:
    settings = get_settings()
    storage = get_storage_backend()

    camera = db.query(Camera).filter(Camera.id == camera_id).first()
    if not camera:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Camera not found.")

    orig_name = Path(file.filename or "upload.mp4").name
    ext = Path(orig_name).suffix.lower()
    if ext not in settings.ALLOWED_VIDEO_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported video extension '{ext}'. Allowed: {settings.ALLOWED_VIDEO_EXTENSIONS}",
        )

    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir) / f"upload{ext}"
        total_bytes = 0
        with open(tmp_path, "wb") as out_f:
            while chunk := await file.read(1024 * 1024):
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=f"File exceeds {settings.MAX_UPLOAD_SIZE_MB} MB limit.",
                    )
                out_f.write(chunk)

        try:
            meta = inspect_video_metadata(tmp_path)
        except VideoIngestionError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid or corrupted video file: {exc}",
            )

        storage_key = f"videos/cam_{camera.id}/{uuid.uuid4().hex}_{orig_name}"
        content_type = "video/x-msvideo" if ext == ".avi" else "video/mp4"
        storage.save_file(storage_key, tmp_path, content_type=content_type)

    expires_at = datetime.now(timezone.utc) + timedelta(days=camera.retention_days)
    video = Video(
        camera_id=camera.id,
        uploaded_by=current_user.id,
        filename=orig_name,
        storage_key=storage_key,
        content_type=content_type,
        file_size_bytes=total_bytes,
        duration_sec=meta.duration_sec,
        fps=meta.fps,
        width=meta.width,
        height=meta.height,
        frame_count=meta.frame_count,
        status="queued" if process_immediately else "uploaded",
        expires_at=expires_at,
    )
    db.add(video)
    db.commit()
    db.refresh(video)

    job = ProcessingJob(
        video_id=video.id,
        status="pending",
        progress_pct=0.0,
        current_stage="queued",
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    if process_immediately:
        if settings.CELERY_TASK_ALWAYS_EAGER:
            background_tasks.add_task(process_video_task.delay, video.id, job.id)
        else:
            task = process_video_task.delay(video.id, job.id)
            job.celery_task_id = str(task.id)
            db.commit()

    record_audit_log(
        db,
        user_id=current_user.id,
        action="video_uploaded",
        resource_type="video",
        resource_id=str(video.id),
        details={"camera_id": camera.id, "filename": orig_name, "size_bytes": total_bytes},
        ip_address=get_client_ip(request),
    )
    return _attach_latest_job(db, video)


@router.post("/{video_id}/process", response_model=ProcessingJobOut)
def trigger_video_processing(
    video_id: int,
    background_tasks: BackgroundTasks,
    sync: bool = Query(default=False),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.ADMIN, UserRole.OPERATOR, UserRole.ANALYST)),
) -> ProcessingJob:
    settings = get_settings()
    video = db.query(Video).filter(Video.id == video_id).first()
    if not video:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video not found.")

    job = ProcessingJob(
        video_id=video.id,
        status="pending",
        progress_pct=0.0,
        current_stage="queued",
    )
    video.status = "queued"
    video.error_message = None
    db.add(job)
    db.commit()
    db.refresh(job)

    if sync or not settings.CELERY_TASK_ALWAYS_EAGER:
        task = process_video_task.delay(video.id, job.id)
        job.celery_task_id = str(task.id)
        db.commit()
        db.refresh(job)
    else:
        background_tasks.add_task(process_video_task.delay, video.id, job.id)
    return job


@router.get("/{video_id}/jobs", response_model=List[ProcessingJobOut])
def list_video_jobs(
    video_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[ProcessingJob]:
    return (
        db.query(ProcessingJob)
        .filter(ProcessingJob.video_id == video_id)
        .order_by(ProcessingJob.id.desc())
        .all()
    )


@router.get("/{video_id}/detections", response_model=List[AnomalyDetectionOut])
def list_video_detections(
    video_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[AnomalyDetection]:
    latest_job = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.video_id == video_id)
        .order_by(ProcessingJob.id.desc())
        .first()
    )
    q = db.query(AnomalyDetection).filter(AnomalyDetection.video_id == video_id)
    if latest_job:
        q = q.filter(AnomalyDetection.job_id == latest_job.id)
    return q.order_by(AnomalyDetection.frame_index.asc()).all()


def stream_file_with_range(
    request: Request,
    file_path: Path,
    media_type: str,
    filename: str,
):
    file_size = file_path.stat().st_size
    range_header = request.headers.get("range")
    common_headers = {
        "Accept-Ranges": "bytes",
        "Content-Disposition": f'inline; filename="{filename}"',
    }
    if not range_header:
        return FileResponse(
            file_path,
            media_type=media_type,
            headers=common_headers,
        )

    try:
        unit, range_spec = range_header.strip().split("=", 1)
        if unit.lower() != "bytes":
            raise ValueError("Unsupported range unit")
        start_str, end_str = range_spec.split("-", 1)
        start = int(start_str) if start_str else 0
        end = int(end_str) if end_str else file_size - 1
        end = min(end, file_size - 1)
        if start < 0 or start > end or start >= file_size:
            return Response(
                status_code=status.HTTP_416_REQUESTED_RANGE_NOT_SATISFIABLE,
                headers={"Content-Range": f"bytes */{file_size}"},
            )
    except ValueError:
        return FileResponse(file_path, media_type=media_type, headers=common_headers)

    chunk_len = end - start + 1

    def _iter_file():
        with open(file_path, "rb") as f:
            f.seek(start)
            remaining = chunk_len
            while remaining > 0:
                buf = f.read(min(65536, remaining))
                if not buf:
                    break
                remaining -= len(buf)
                yield buf

    return StreamingResponse(
        _iter_file(),
        status_code=status.HTTP_206_PARTIAL_CONTENT,
        media_type=media_type,
        headers={
            **common_headers,
            "Content-Range": f"bytes {start}-{end}/{file_size}",
            "Content-Length": str(chunk_len),
        },
    )


@router.get("/{video_id}/stream")
def stream_video(
    video_id: int,
    request: Request,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    video = db.query(Video).filter(Video.id == video_id).first()
    if not video:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video not found.")
    storage = get_storage_backend()
    signed = storage.get_access_url(video.storage_key)
    if signed:
        return RedirectResponse(url=signed)
    try:
        path = storage.resolve_local_path(video.storage_key)
    except FileNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Video file missing.")

    playable_path, media_type = ensure_browser_playable_video(
        path, storage, cache_key=f"web_previews/vid_{video.id}.webm"
    )
    return stream_file_with_range(request, playable_path, media_type, video.filename)


@router.get("/{video_id}/heatmap/{frame_index}")
def get_frame_heatmap(
    video_id: int,
    frame_index: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    det = (
        db.query(AnomalyDetection)
        .filter(
            AnomalyDetection.video_id == video_id,
            AnomalyDetection.frame_index == frame_index,
        )
        .order_by(AnomalyDetection.id.desc())
        .first()
    )
    if not det or not det.heatmap_key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Heatmap not found.")
    storage = get_storage_backend()
    data = storage.read_bytes(det.heatmap_key)
    return Response(content=data, media_type="image/jpeg")
