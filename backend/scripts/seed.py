"""Development-only seed script for local Admin and Security Operator accounts.

Safety guards:
- Refuses to run unless ENVIRONMENT is 'development', 'dev', or 'local'.
- Never hardcodes passwords or resets existing users' passwords.
- Reads credentials from environment variables or interactive hidden prompt:
    SEED_ADMIN_EMAIL       (default: admin@sentinel.example.com)
    SEED_ADMIN_USERNAME    (default: admin)
    SEED_ADMIN_PASSWORD    (required only if admin user does not yet exist)
    SEED_OPERATOR_EMAIL    (default: operator@sentinel.example.com)
    SEED_OPERATOR_USERNAME (default: operator)
    SEED_OPERATOR_PASSWORD (required only if operator user does not yet exist)
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.api.v1.auth import ensure_default_roles
from backend.app.core.config import get_settings
from backend.app.core.database import Base, SessionLocal, engine
from backend.app.core.security import UserRole, hash_password
from backend.app.models.camera import Camera
from backend.app.models.processing import ModelVersion
from backend.app.models.user import User

ALLOWED_DEV_ENVS = {"development", "dev", "local"}


def assert_development_environment() -> None:
    env_name = os.environ.get("ENVIRONMENT", get_settings().ENVIRONMENT).strip().lower()
    if env_name not in ALLOWED_DEV_ENVS:
        raise RuntimeError(
            f"Refusing to run development seed in non-development ENVIRONMENT='{env_name}'."
        )


def _resolve_password(env_var: str, label: str) -> str:
    pwd = os.environ.get(env_var)
    if pwd:
        if len(pwd) < 8:
            raise ValueError(f"{env_var} must be at least 8 characters.")
        return pwd
    if sys.stdin.isatty():
        pwd = getpass.getpass(f"Enter password for local {label} account (min 8 chars): ")
        if len(pwd) < 8:
            raise ValueError(f"Password for {label} must be at least 8 characters.")
        return pwd
    raise ValueError(
        f"{env_var} is not set. Set {env_var} in your PowerShell session or .env file "
        "before running seed.py non-interactively."
    )


def _ensure_dev_account(
    db,
    *,
    roles: dict,
    role_enum: UserRole,
    username: str,
    email: str,
    full_name: str,
    password_env_var: str,
) -> User:
    existing = (
        db.query(User)
        .filter((User.email == email) | (User.username == username))
        .first()
    )
    if existing:
        print(f"{role_enum.value.capitalize()} account already exists: {existing.username}")
        return existing

    plain_password = _resolve_password(password_env_var, role_enum.value)
    user = User(
        email=email,
        username=username,
        full_name=full_name,
        hashed_password=hash_password(plain_password),
        role_id=roles[role_enum.value].id,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    print(f"Created local {role_enum.value} account: {user.username} ({user.email})")
    return user


def seed(db_session=None) -> None:
    assert_development_environment()
    Base.metadata.create_all(bind=engine)
    owns_session = db_session is None
    db = db_session or SessionLocal()
    try:
        roles = ensure_default_roles(db)

        admin_email = os.environ.get("SEED_ADMIN_EMAIL", "admin@sentinel.example.com").lower()
        admin_username = os.environ.get("SEED_ADMIN_USERNAME", "admin")
        _ensure_dev_account(
            db,
            roles=roles,
            role_enum=UserRole.ADMIN,
            username=admin_username,
            email=admin_email,
            full_name="System Administrator",
            password_env_var="SEED_ADMIN_PASSWORD",
        )

        operator_email = os.environ.get(
            "SEED_OPERATOR_EMAIL", "operator@sentinel.example.com"
        ).lower()
        operator_username = os.environ.get("SEED_OPERATOR_USERNAME", "operator")
        _ensure_dev_account(
            db,
            roles=roles,
            role_enum=UserRole.OPERATOR,
            username=operator_username,
            email=operator_email,
            full_name="Security Operator",
            password_env_var="SEED_OPERATOR_PASSWORD",
        )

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

        trained_ckpt = ROOT / "data" / "storage" / "models" / "conv_autoencoder_baseline.pt"
        trained_onnx = ROOT / "data" / "storage" / "models" / "conv_autoencoder_baseline.onnx"
        eval_json = ROOT / "data" / "storage" / "models" / "evaluation_metrics.json"

        if db.query(ModelVersion).count() == 0:
            if trained_ckpt.exists():
                metrics = (
                    json.loads(eval_json.read_text(encoding="utf-8"))
                    if eval_json.exists()
                    else None
                )
                baseline = ModelVersion(
                    name="ConvAutoencoder Baseline",
                    architecture="conv_autoencoder",
                    version="1.0.0",
                    checkpoint_key="models/conv_autoencoder_baseline.pt",
                    onnx_key="models/conv_autoencoder_baseline.onnx"
                    if trained_onnx.exists()
                    else None,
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
        if owns_session:
            db.close()


def deactivate_dev_accounts(db_session=None) -> int:
    """Safely deactivate seeded local admin and operator accounts without touching other users."""
    assert_development_environment()
    owns_session = db_session is None
    db = db_session or SessionLocal()
    try:
        admin_username = os.environ.get("SEED_ADMIN_USERNAME", "admin")
        operator_username = os.environ.get("SEED_OPERATOR_USERNAME", "operator")
        targets = (
            db.query(User)
            .filter(User.username.in_([admin_username, operator_username]))
            .all()
        )
        for u in targets:
            u.is_active = False
        db.commit()
        print(f"Deactivated {len(targets)} local development test account(s).")
        return len(targets)
    finally:
        if owns_session:
            db.close()


def reset_admin_password(db_session=None) -> User:
    """Development-only: update the existing admin user's password in-place without touching other users."""
    assert_development_environment()
    owns_session = db_session is None
    db = db_session or SessionLocal()
    try:
        admin_username = os.environ.get("SEED_ADMIN_USERNAME", "admin")
        admin = (
            db.query(User)
            .join(User.role)
            .filter(User.username == admin_username, User.role.has(name=UserRole.ADMIN.value))
            .first()
        )
        if not admin:
            raise ValueError(f"Admin account '{admin_username}' was not found.")

        new_password = _resolve_password("SEED_ADMIN_PASSWORD", f"{admin_username} (reset)")
        admin.hashed_password = hash_password(new_password)
        db.commit()
        db.refresh(admin)
        print(f"Password updated for local admin account: {admin.username}")
        return admin
    finally:
        if owns_session:
            db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed local development Admin and Operator accounts.")
    parser.add_argument(
        "--deactivate",
        action="store_true",
        help="Deactivate the seeded local admin and operator accounts.",
    )
    parser.add_argument(
        "--reset-admin-password",
        action="store_true",
        help="Development-only: reset password for the existing local admin account.",
    )
    args = parser.parse_args()
    try:
        if args.deactivate:
            deactivate_dev_accounts()
        elif args.reset_admin_password:
            reset_admin_password()
        else:
            seed()
    except (RuntimeError, ValueError) as exc:
        print(f"Error: {exc}")
        sys.exit(1)
