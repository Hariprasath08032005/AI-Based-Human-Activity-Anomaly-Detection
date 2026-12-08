from __future__ import annotations

from pathlib import Path
from typing import List
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from sqlalchemy.orm import Session

from backend.app.api.deps import get_client_ip, get_current_user, require_roles
from backend.app.core.database import get_db
from backend.app.core.security import UserRole
from backend.app.models.processing import ModelVersion
from backend.app.models.user import User
from backend.app.schemas.model_version import ModelVersionCreate, ModelVersionOut
from backend.app.services.audit import record_audit_log
from backend.app.services.storage import get_storage_backend

router = APIRouter(prefix="/models", tags=["Model Management"])


@router.get("", response_model=List[ModelVersionOut])
def list_models(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[ModelVersion]:
    return db.query(ModelVersion).order_by(ModelVersion.created_at.desc(), ModelVersion.id.desc()).all()


@router.post("", response_model=ModelVersionOut, status_code=status.HTTP_201_CREATED)
def register_model(
    payload: ModelVersionCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN)),
) -> ModelVersion:
    if payload.is_active:
        db.query(ModelVersion).update({ModelVersion.is_active: False})

    model = ModelVersion(**payload.model_dump())
    db.add(model)
    db.commit()
    db.refresh(model)

    record_audit_log(
        db,
        user_id=current_user.id,
        action="model_registered",
        resource_type="model_version",
        resource_id=str(model.id),
        details={"name": model.name, "version": model.version, "status": model.status},
        ip_address=get_client_ip(request),
    )
    return model


@router.post("/upload-checkpoint", response_model=ModelVersionOut, status_code=status.HTTP_201_CREATED)
async def upload_model_checkpoint(
    request: Request,
    name: str = Form(...),
    version: str = Form(...),
    architecture: str = Form(default="conv_autoencoder"),
    training_dataset: str = Form(default="Normal Activity Footage"),
    input_size: int = Form(default=64),
    activate: bool = Form(default=True),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN)),
) -> ModelVersion:
    ext = Path(file.filename or "model.pt").suffix.lower()
    if ext not in {".pt", ".pth", ".onnx"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported checkpoint extension. Use .pt, .pth, or .onnx.",
        )

    storage = get_storage_backend()
    key = f"models/{uuid.uuid4().hex}_{Path(file.filename or 'model.pt').name}"
    data = await file.read()
    storage.save_bytes(key, data)

    if activate:
        db.query(ModelVersion).update({ModelVersion.is_active: False})

    model = ModelVersion(
        name=name,
        architecture=architecture,
        version=version,
        checkpoint_key=key if ext in {".pt", ".pth"} else None,
        onnx_key=key if ext == ".onnx" else None,
        status="ready",
        is_active=activate,
        training_dataset=training_dataset,
        input_size=input_size,
    )
    db.add(model)
    db.commit()
    db.refresh(model)

    record_audit_log(
        db,
        user_id=current_user.id,
        action="model_checkpoint_uploaded",
        resource_type="model_version",
        resource_id=str(model.id),
        details={"name": name, "version": version, "storage_key": key},
        ip_address=get_client_ip(request),
    )
    return model


@router.post("/{model_id}/activate", response_model=ModelVersionOut)
def activate_model(
    model_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN)),
) -> ModelVersion:
    model = db.query(ModelVersion).filter(ModelVersion.id == model_id).first()
    if not model:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model version not found.")

    db.query(ModelVersion).update({ModelVersion.is_active: False})
    model.is_active = True
    db.commit()
    db.refresh(model)

    record_audit_log(
        db,
        user_id=current_user.id,
        action="model_activated",
        resource_type="model_version",
        resource_id=str(model.id),
        details={"name": model.name, "version": model.version},
        ip_address=get_client_ip(request),
    )
    return model
