"""Development seed script.

Reads initial administrator credentials from environment variables:
  SEED_ADMIN_EMAIL (default: admin@anomaly-platform.local)
  SEED_ADMIN_USERNAME (default: admin)
  SEED_ADMIN_PASSWORD (required in non-dev or read from env; never hardcode production credentials)
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.api.v1.auth import ensure_default_roles
from backend.app.core.database import Base, SessionLocal, engine
from backend.app.core.security import UserRole, hash_password
from backend.app.models.camera import Camera
from backend.app.models.processing import ModelVersion
from backend.app.models.user import User


def seed() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        roles = ensure_default_roles(db)

        admin_email = os.environ.get("SEED_ADMIN_EMAIL", "admin@sentinel.example.com").lower()
        admin_username = os.environ.get("SEED_ADMIN_USERNAME", "admin")
        admin_password = os.environ.get("SEED_ADMIN_PASSWORD")
        if not admin_password:
            print(
                "SEED_ADMIN_PASSWORD is not set. Set SEED_ADMIN_PASSWORD in your environment "
                "or .env file before running seed.py."
            )
            sys.exit(1)

        existing_admin = (
            db.query(User)
            .filter((User.email == admin_email) | (User.username == admin_username))
            .first()
        )
        if not existing_admin:
            admin = User(
                email=admin_email,
                username=admin_username,
                full_name="System Administrator",
                hashed_password=hash_password(admin_password),
                role_id=roles[UserRole.ADMIN.value].id,
                is_active=True,
            )
            db.add(admin)
            db.commit()
            print(f"Created initial admin account: {admin_username} ({admin_email})")
        else:
            print(f"Admin account already exists: {existing_admin.username}")

        # Seed default camera if none exist
        if db.query(Camera).count() == 0:
            default_cam = Camera(
                name="CAM-01 Main Walkway",
                location_group="North Entrance",
                scene_description="Primary pedestrian walkway monitored via uploaded video clips.",
                source_type="upload",
                target_fps=5.0,
                resolution_width=640,
                resolution_height=360,
                anomaly_threshold=0.65,
                adaptive_threshold_enabled=True,
                min_anomaly_duration_sec=0.8,
                retention_days=30,
                is_active=True,
            )
            db.add(default_cam)
            db.commit()
            print("Created default camera: CAM-01 Main Walkway")

        # Seed baseline model record: register trained checkpoint if present, else mark not_trained
        trained_ckpt = ROOT / "data" / "storage" / "models" / "conv_autoencoder_baseline.pt"
        trained_onnx = ROOT / "data" / "storage" / "models" / "conv_autoencoder_baseline.onnx"
        eval_json = ROOT / "data" / "storage" / "models" / "evaluation_metrics.json"
        import json

        if db.query(ModelVersion).count() == 0:
            if trained_ckpt.exists():
                metrics = json.loads(eval_json.read_text(encoding="utf-8")) if eval_json.exists() else None
                baseline = ModelVersion(
                    name="ConvAutoencoder Baseline",
                    architecture="conv_autoencoder",
                    version="1.0.0",
                    checkpoint_key="models/conv_autoencoder_baseline.pt",
                    onnx_key="models/conv_autoencoder_baseline.onnx" if trained_onnx.exists() else None,
                    status="ready",
                    is_active=True,
                    training_dataset="normal_walkway.mp4",
                    input_size=64,
                    metrics=metrics,
                    notes="Trained on normal activity footage only; calibrated MSE reconstruction scoring.",
                )
                db.add(baseline)
                db.commit()
                print("Registered trained ConvAutoencoder Baseline (status: ready)")
            else:
                baseline = ModelVersion(
                    name="ConvAutoencoder Baseline",
                    architecture="conv_autoencoder",
                    version="0.1.0-untrained",
                    status="not_trained",
                    is_active=True,
                    input_size=64,
                    notes=(
                        "Initial unregistered placeholder. Run training/train_autoencoder.py on normal "
                        "footage and register the trained checkpoint to enable trained inference."
                    ),
                )
                db.add(baseline)
                db.commit()
                print("Created initial model registry entry (status: not_trained)")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
