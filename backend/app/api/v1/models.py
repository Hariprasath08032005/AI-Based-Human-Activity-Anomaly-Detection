from __future__ import annotations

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
from sqlalchemy.orm import Session

from ai_engine.models.autoencoder import load_autoencoder_checkpoint
from backend.app.api.deps import get_client_ip, get_current_user, require_roles
from backend.app.core.database import SessionLocal, get_db
from backend.app.core.security import UserRole
from backend.app.models.camera import Camera, Video
from backend.app.models.incident import Incident
from backend.app.models.processing import ModelVersion
from backend.app.models.user import User
from backend.app.schemas.model_version import (
    ModelTrainRequest,
    ModelVersionCreate,
    ModelVersionOut,
)
from backend.app.services.audit import record_audit_log
from backend.app.services.storage import get_storage_backend
from training.train_autoencoder import train_autoencoder

router = APIRouter(prefix="/models", tags=["Model Management"])


def _to_out(db: Session, m: ModelVersion) -> ModelVersionOut:
    out = ModelVersionOut.model_validate(m)
    if m.camera_id is not None:
        cam = db.query(Camera).filter(Camera.id == m.camera_id).first()
        out.camera_name = cam.name if cam else f"Camera #{m.camera_id}"
    else:
        out.camera_name = "Global"
    return out


def _deactivate_scope(db: Session, camera_id: Optional[int]) -> None:
    q = db.query(ModelVersion)
    if camera_id is None:
        q = q.filter(ModelVersion.camera_id.is_(None))
    else:
        q = q.filter(ModelVersion.camera_id == camera_id)
    q.update({ModelVersion.is_active: False})


def _run_scene_training_job(
    model_id: int,
    camera_id: int,
    video_storage_keys: List[str],
    epochs: int,
    input_size: int,
) -> None:
    db = SessionLocal()
    storage = get_storage_backend()
    try:
        model = db.query(ModelVersion).filter(ModelVersion.id == model_id).first()
        if not model:
            return
        local_paths = [storage.resolve_local_path(k) for k in video_storage_keys]
        with tempfile.TemporaryDirectory() as tmpdir:
            summary = train_autoencoder(
                local_paths,
                Path(tmpdir),
                epochs=epochs,
                batch_size=16,
                input_size=input_size,
            )
            ckpt_file = Path(summary["checkpoint_path"])
            onnx_file = Path(summary["onnx_path"])
            # Verify saved checkpoint is genuinely loadable before marking ready
            load_autoencoder_checkpoint(ckpt_file, device="cpu")

            tag = uuid.uuid4().hex[:8]
            ckpt_key = f"models/cam_{camera_id}/{tag}_conv_autoencoder.pt"
            onnx_key = f"models/cam_{camera_id}/{tag}_conv_autoencoder.onnx"
            storage.save_file(ckpt_key, ckpt_file)
            storage.save_file(onnx_key, onnx_file)

        _deactivate_scope(db, camera_id)
        model.checkpoint_key = ckpt_key
        model.onnx_key = onnx_key
        model.status = "ready"
        model.is_active = True
        model.metrics = {
            "train_frames": summary["train_frames"],
            "val_frames": summary["val_frames"],
            "best_val_mse": summary["best_val_mse"],
        }
        model.notes = (
            f"Trained on {summary['train_frames']} normal frames "
            f"(val_mse={summary['best_val_mse']:.6f})."
        )
        db.commit()
    except Exception as exc:
        model = db.query(ModelVersion).filter(ModelVersion.id == model_id).first()
        if model:
            model.status = "failed"
            model.is_active = False
            model.notes = f"Training failed: {exc}"
            db.commit()
    finally:
        db.close()


@router.get("", response_model=List[ModelVersionOut])
def list_models(
    camera_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> List[ModelVersionOut]:
    q = db.query(ModelVersion)
    if camera_id is not None:
        q = q.filter(ModelVersion.camera_id == camera_id)
    rows = q.order_by(ModelVersion.created_at.desc(), ModelVersion.id.desc()).all()
    return [_to_out(db, r) for r in rows]


@router.post("/train", response_model=ModelVersionOut, status_code=status.HTTP_202_ACCEPTED)
def start_scene_training(
    payload: ModelTrainRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    sync: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN)),
) -> ModelVersionOut:
    camera = db.query(Camera).filter(Camera.id == payload.camera_id).first()
    if not camera:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Camera not found.")

    # Prevent duplicate concurrent training for the same scene
    in_progress = (
        db.query(ModelVersion)
        .filter(ModelVersion.camera_id == camera.id, ModelVersion.status == "training")
        .first()
    )
    if in_progress:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Training is already in progress for camera '{camera.name}'.",
        )

    videos = db.query(Video).filter(Video.id.in_(payload.video_ids)).all()
    if len(videos) != len(set(payload.video_ids)):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="One or more selected training videos were not found.",
        )

    storage = get_storage_backend()
    video_keys: List[str] = []
    filenames: List[str] = []
    for v in videos:
        if v.camera_id != camera.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Video '{v.filename}' belongs to a different camera.",
            )
        if v.status == "failed" or not storage.exists(v.storage_key):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Video '{v.filename}' is not readable for training.",
            )
        # Normal-only guard: reject videos with unreviewed or confirmed true_alert incidents
        abnormal_count = (
            db.query(Incident)
            .filter(
                Incident.video_id == v.id,
                Incident.status.in_(["unreviewed", "true_alert"]),
            )
            .count()
        )
        if abnormal_count > 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Video '{v.filename}' contains {abnormal_count} unreviewed or true-alert "
                    "incident(s) and cannot be used as normal-only training footage."
                ),
            )
        video_keys.append(v.storage_key)
        filenames.append(v.filename)

    model = ModelVersion(
        name=payload.name,
        camera_id=camera.id,
        architecture="conv_autoencoder",
        version=payload.version,
        status="training",
        is_active=False,
        training_dataset=", ".join(filenames),
        input_size=payload.input_size,
        config={"epochs": payload.epochs, "video_ids": payload.video_ids},
        notes=f"Training queued on {len(video_keys)} normal video(s) for {camera.name}.",
    )
    db.add(model)
    db.commit()
    db.refresh(model)

    record_audit_log(
        db,
        user_id=current_user.id,
        action="model_training_started",
        resource_type="model_version",
        resource_id=str(model.id),
        details={"camera_id": camera.id, "video_ids": payload.video_ids, "epochs": payload.epochs},
        ip_address=get_client_ip(request),
    )

    if sync:
        _run_scene_training_job(
            model.id, camera.id, video_keys, payload.epochs, payload.input_size
        )
        db.refresh(model)
    else:
        background_tasks.add_task(
            _run_scene_training_job,
            model.id,
            camera.id,
            video_keys,
            payload.epochs,
            payload.input_size,
        )
    return _to_out(db, model)


@router.post("", response_model=ModelVersionOut, status_code=status.HTTP_201_CREATED)
def register_model(
    payload: ModelVersionCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN)),
) -> ModelVersionOut:
    if payload.is_active:
        _deactivate_scope(db, payload.camera_id)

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
        details={
            "name": model.name,
            "version": model.version,
            "status": model.status,
            "camera_id": model.camera_id,
        },
        ip_address=get_client_ip(request),
    )
    return _to_out(db, model)


@router.post("/upload-checkpoint", response_model=ModelVersionOut, status_code=status.HTTP_201_CREATED)
async def upload_model_checkpoint(
    request: Request,
    name: str = Form(...),
    version: str = Form(...),
    camera_id: Optional[int] = Form(default=None),
    architecture: str = Form(default="conv_autoencoder"),
    training_dataset: str = Form(default="Normal Activity Footage"),
    input_size: int = Form(default=64),
    activate: bool = Form(default=True),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN)),
) -> ModelVersionOut:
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
        _deactivate_scope(db, camera_id)

    model = ModelVersion(
        name=name,
        camera_id=camera_id,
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
        details={"name": name, "version": version, "camera_id": camera_id},
        ip_address=get_client_ip(request),
    )
    return _to_out(db, model)


@router.post("/{model_id}/activate", response_model=ModelVersionOut)
def activate_model(
    model_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN)),
) -> ModelVersionOut:
    model = db.query(ModelVersion).filter(ModelVersion.id == model_id).first()
    if not model:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model version not found.")
    if model.status != "ready":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot activate model with status '{model.status}'.",
        )

    _deactivate_scope(db, model.camera_id)
    model.is_active = True
    db.commit()
    db.refresh(model)

    record_audit_log(
        db,
        user_id=current_user.id,
        action="model_activated",
        resource_type="model_version",
        resource_id=str(model.id),
        details={"name": model.name, "version": model.version, "camera_id": model.camera_id},
        ip_address=get_client_ip(request),
    )
    return _to_out(db, model)
