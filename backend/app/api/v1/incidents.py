from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse, RedirectResponse, Response
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from backend.app.api.deps import get_client_ip, get_current_user, require_roles
from backend.app.core.config import get_settings
from backend.app.core.database import get_db
from backend.app.core.security import UserRole
from backend.app.models.camera import Camera, Video
from backend.app.models.incident import Incident, IncidentFeedback
from backend.app.models.user import User
from backend.app.schemas.incident import IncidentFeedbackCreate, IncidentOut
from backend.app.services.audit import record_audit_log
from backend.app.services.clip_extractor import extract_incident_clip_and_thumbnail
from backend.app.services.reports import generate_incident_pdf
from backend.app.services.storage import get_storage_backend
from backend.app.services.video_ingestion import ensure_browser_playable_video
from backend.app.api.v1.videos import stream_file_with_range

router = APIRouter(prefix="/incidents", tags=["Incidents & Review"])


def _to_out(db: Session, inc: Incident) -> IncidentOut:
    user_ids = {fb.user_id for fb in inc.feedback_items if fb.user_id is not None}
    if inc.reviewed_by is not None:
        user_ids.add(inc.reviewed_by)
    usernames: dict[int, str] = {}
    if user_ids:
        usernames = dict(
            db.query(User.id, User.username).filter(User.id.in_(user_ids)).all()
        )
    out = IncidentOut.model_validate(inc)
    out.camera_name = inc.camera.name if inc.camera else None
    out.reviewed_by_username = usernames.get(inc.reviewed_by) if inc.reviewed_by else None
    for fb_out in out.feedback_items:
        if fb_out.user_id is not None:
            fb_out.reviewer_username = usernames.get(fb_out.user_id)
    return out


@router.get("", response_model=List[IncidentOut])
def list_incidents(
    camera_id: Optional[int] = Query(default=None),
    severity: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    search: Optional[str] = Query(default=None, max_length=120),
    date_from: Optional[datetime] = Query(default=None),
    date_to: Optional[datetime] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> List[IncidentOut]:
    q = db.query(Incident).options(
        joinedload(Incident.camera),
        joinedload(Incident.feedback_items),
    )
    if camera_id is not None:
        q = q.filter(Incident.camera_id == camera_id)
    if severity:
        q = q.filter(Incident.severity == severity)
    if status_filter:
        q = q.filter(Incident.status == status_filter)
    if search and search.strip():
        term = f"%{search.strip()}%"
        conds = [
            Incident.explanation.ilike(term),
            Incident.camera.has(Camera.name.ilike(term)),
        ]
        if search.strip().isdigit():
            conds.append(Incident.id == int(search.strip()))
        q = q.filter(or_(*conds))
    if date_from:
        q = q.filter(Incident.created_at >= date_from)
    if date_to:
        q = q.filter(Incident.created_at <= date_to)
    items = q.order_by(Incident.created_at.desc(), Incident.id.desc()).limit(limit).all()
    return [_to_out(db, item) for item in items]


@router.get("/{incident_id}", response_model=IncidentOut)
def get_incident(
    incident_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> IncidentOut:
    inc = (
        db.query(Incident)
        .options(joinedload(Incident.camera), joinedload(Incident.feedback_items))
        .filter(Incident.id == incident_id)
        .first()
    )
    if not inc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found.")
    return _to_out(db, inc)


@router.post("/{incident_id}/review", response_model=IncidentOut)
def review_incident(
    incident_id: int,
    payload: IncidentFeedbackCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.OPERATOR)),
) -> IncidentOut:
    inc = (
        db.query(Incident)
        .options(joinedload(Incident.camera), joinedload(Incident.feedback_items))
        .filter(Incident.id == incident_id)
        .first()
    )
    if not inc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found.")

    inc.status = payload.decision
    inc.reviewed_by = current_user.id
    inc.reviewed_at = datetime.now(timezone.utc)

    fb = IncidentFeedback(
        incident_id=inc.id,
        user_id=current_user.id,
        decision=payload.decision,
        notes=payload.notes,
        suggested_threshold=payload.suggested_threshold,
    )
    db.add(fb)
    db.commit()
    db.refresh(inc)

    record_audit_log(
        db,
        user_id=current_user.id,
        action="incident_reviewed",
        resource_type="incident",
        resource_id=str(inc.id),
        details={
            "decision": payload.decision,
            "suggested_threshold": payload.suggested_threshold,
        },
        ip_address=get_client_ip(request),
    )
    inc = (
        db.query(Incident)
        .options(joinedload(Incident.camera), joinedload(Incident.feedback_items))
        .filter(Incident.id == incident_id)
        .one()
    )
    return _to_out(db, inc)


@router.get("/{incident_id}/clip")
def get_incident_clip(
    incident_id: int,
    request: Request,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    inc = db.query(Incident).filter(Incident.id == incident_id).first()
    if not inc or not inc.clip_storage_key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident clip not found.")
    storage = get_storage_backend()
    signed = storage.get_access_url(inc.clip_storage_key)
    if signed:
        return RedirectResponse(url=signed)
    path = storage.resolve_local_path(inc.clip_storage_key)
    playable_path, media_type = ensure_browser_playable_video(
        path, storage, cache_key=f"web_previews/inc_{inc.id}.webm"
    )
    return stream_file_with_range(request, playable_path, media_type, f"incident_{inc.id}.mp4")


@router.post("/{incident_id}/retry-clip", response_model=IncidentOut)
def retry_incident_clip_extraction(
    incident_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.ADMIN, UserRole.OPERATOR)),
) -> IncidentOut:
    settings = get_settings()
    inc = (
        db.query(Incident)
        .options(joinedload(Incident.camera), joinedload(Incident.feedback_items))
        .filter(Incident.id == incident_id)
        .first()
    )
    if not inc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found.")
    video = db.query(Video).filter(Video.id == inc.video_id).first()
    if not video:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source video not found.")

    storage = get_storage_backend()
    video_path = storage.resolve_local_path(video.storage_key)
    clip_key, thumb_key, clip_err = extract_incident_clip_and_thumbnail(
        video_path=video_path,
        storage=storage,
        camera_id=inc.camera_id,
        video_id=inc.video_id,
        incident_idx=inc.id,
        job_id=inc.job_id,
        start_sec=inc.start_timestamp_sec,
        end_sec=inc.end_timestamp_sec,
        peak_bbox=inc.bounding_box,
        pre_buffer_sec=settings.INCIDENT_CLIP_PRE_SEC,
        post_buffer_sec=settings.INCIDENT_CLIP_POST_SEC,
    )
    if clip_err:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Clip extraction failed: {clip_err}",
        )
    inc.clip_storage_key = clip_key
    if thumb_key:
        inc.thumbnail_key = thumb_key
    db.commit()
    db.refresh(inc)
    return _to_out(db, inc)


@router.get("/{incident_id}/thumbnail")
def get_incident_thumbnail(
    incident_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    inc = db.query(Incident).filter(Incident.id == incident_id).first()
    if not inc or not inc.thumbnail_key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thumbnail not found.")
    storage = get_storage_backend()
    data = storage.read_bytes(inc.thumbnail_key)
    return Response(content=data, media_type="image/jpeg")


@router.get("/{incident_id}/report/pdf")
def download_incident_pdf(
    incident_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    inc = (
        db.query(Incident)
        .options(joinedload(Incident.camera), joinedload(Incident.feedback_items))
        .filter(Incident.id == incident_id)
        .first()
    )
    if not inc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found.")
    video = db.query(Video).filter(Video.id == inc.video_id).first()
    storage = get_storage_backend()
    thumb_bytes = None
    if inc.thumbnail_key and storage.exists(inc.thumbnail_key):
        thumb_bytes = storage.read_bytes(inc.thumbnail_key)

    pdf_bytes = generate_incident_pdf(
        inc,
        camera_name=inc.camera.name if inc.camera else f"Camera #{inc.camera_id}",
        video_filename=video.filename if video else f"video_{inc.video_id}.mp4",
        thumbnail_bytes=thumb_bytes,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="incident_{inc.id}_report.pdf"'},
    )
