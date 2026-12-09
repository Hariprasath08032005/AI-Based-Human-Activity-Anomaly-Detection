from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from backend.app.api.deps import get_client_ip, get_current_user, require_roles
from backend.app.core.database import get_db
from backend.app.core.security import UserRole
from backend.app.models.camera import Camera
from backend.app.models.user import User
from backend.app.schemas.camera import (
    CameraCreate,
    CameraOut,
    CameraStreamStatusOut,
    CameraUpdate,
    mask_rtsp_credentials,
)
from backend.app.services.audit import record_audit_log
from backend.app.services.video_ingestion import probe_rtsp_stream

router = APIRouter(prefix="/cameras", tags=["Cameras"])


def _to_out(cam: Camera) -> CameraOut:
    out = CameraOut.model_validate(cam)
    out.has_rtsp_url = bool(cam.rtsp_url)
    out.rtsp_url_masked = mask_rtsp_credentials(cam.rtsp_url)
    return out


@router.get("", response_model=List[CameraOut])
def list_cameras(
    location_group: Optional[str] = Query(default=None),
    is_active: Optional[bool] = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> List[CameraOut]:
    q = db.query(Camera)
    if location_group:
        q = q.filter(Camera.location_group == location_group)
    if is_active is not None:
        q = q.filter(Camera.is_active == is_active)
    return [_to_out(c) for c in q.order_by(Camera.id.asc()).all()]


@router.get("/{camera_id}", response_model=CameraOut)
def get_camera(
    camera_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> CameraOut:
    cam = db.query(Camera).filter(Camera.id == camera_id).first()
    if not cam:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Camera not found.")
    return _to_out(cam)


@router.post("", response_model=CameraOut, status_code=status.HTTP_201_CREATED)
def create_camera(
    payload: CameraCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.OPERATOR)),
) -> CameraOut:
    if db.query(Camera).filter(Camera.name == payload.name).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Camera '{payload.name}' already exists.",
        )
    cam = Camera(**payload.model_dump())
    db.add(cam)
    db.commit()
    db.refresh(cam)

    record_audit_log(
        db,
        user_id=current_user.id,
        action="camera_created",
        resource_type="camera",
        resource_id=str(cam.id),
        details={
            "name": cam.name,
            "location_group": cam.location_group,
            "source_type": cam.source_type,
        },
        ip_address=get_client_ip(request),
    )
    return _to_out(cam)


@router.patch("/{camera_id}", response_model=CameraOut)
def update_camera(
    camera_id: int,
    payload: CameraUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN, UserRole.OPERATOR)),
) -> CameraOut:
    cam = db.query(Camera).filter(Camera.id == camera_id).first()
    if not cam:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Camera not found.")
    updates = payload.model_dump(exclude_unset=True)
    if "name" in updates and updates["name"] != cam.name:
        if db.query(Camera).filter(Camera.name == updates["name"]).first():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Camera '{updates['name']}' already exists.",
            )
    # Preserve existing RTSP URL when editing other fields if rtsp_url is omitted/blank
    if updates.get("rtsp_url") is None and "rtsp_url" in updates:
        updates.pop("rtsp_url")

    next_source_type = updates.get("source_type", cam.source_type)
    next_rtsp = updates.get("rtsp_url", cam.rtsp_url)
    if next_source_type == "rtsp" and not next_rtsp:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="rtsp_url is required when source_type is 'rtsp'.",
        )

    for k, v in updates.items():
        setattr(cam, k, v)
    db.commit()
    db.refresh(cam)

    record_audit_log(
        db,
        user_id=current_user.id,
        action="camera_updated",
        resource_type="camera",
        resource_id=str(cam.id),
        details={"updated_fields": [k for k in updates.keys() if k != "rtsp_url"]},
        ip_address=get_client_ip(request),
    )
    return _to_out(cam)


@router.post("/{camera_id}/test-stream", response_model=CameraStreamStatusOut)
def test_camera_stream(
    camera_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles(UserRole.ADMIN, UserRole.OPERATOR)),
) -> CameraStreamStatusOut:
    cam = db.query(Camera).filter(Camera.id == camera_id).first()
    if not cam:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Camera not found.")

    now = datetime.now(timezone.utc)
    if cam.source_type != "rtsp" or not cam.rtsp_url:
        return CameraStreamStatusOut(
            camera_id=cam.id,
            source_type=cam.source_type,
            reachable=False,
            status="not_applicable",
            detail="Camera is configured for uploaded videos (no live RTSP/ONVIF stream).",
            checked_at=now,
        )

    reachable, detail = probe_rtsp_stream(cam.rtsp_url)
    return CameraStreamStatusOut(
        camera_id=cam.id,
        source_type=cam.source_type,
        reachable=reachable,
        status="online" if reachable else "unreachable",
        detail=detail,
        checked_at=now,
    )


@router.delete("/{camera_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_camera(
    camera_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN)),
) -> None:
    cam = db.query(Camera).filter(Camera.id == camera_id).first()
    if not cam:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Camera not found.")
    name = cam.name
    db.delete(cam)
    db.commit()

    record_audit_log(
        db,
        user_id=current_user.id,
        action="camera_deleted",
        resource_type="camera",
        resource_id=str(camera_id),
        details={"name": name},
        ip_address=get_client_ip(request),
    )
