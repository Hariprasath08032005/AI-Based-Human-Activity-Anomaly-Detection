from __future__ import annotations

import os
import secrets
from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "AI-Based Human Activity Anomaly Detection"
    APP_VERSION: str = "1.0.0"
    ENVIRONMENT: str = "development"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"

    # Security & JWT
    SECRET_KEY: str = Field(
        default_factory=lambda: os.environ.get("SECRET_KEY") or secrets.token_urlsafe(32)
    )
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    # Database (defaults to local SQLite for standalone dev; PostgreSQL in Docker/prod)
    DATABASE_URL: str = f"sqlite:///{(PROJECT_ROOT / 'data' / 'anomaly_platform.db').as_posix()}"

    # Redis & Celery
    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/1"
    CELERY_TASK_ALWAYS_EAGER: bool = True

    # Storage (local or s3)
    STORAGE_BACKEND: str = "local"
    LOCAL_STORAGE_DIR: str = str(PROJECT_ROOT / "data" / "storage")
    S3_BUCKET: str = "anomaly-detection-media"
    S3_ENDPOINT_URL: str | None = None
    AWS_ACCESS_KEY_ID: str | None = None
    AWS_SECRET_ACCESS_KEY: str | None = None
    AWS_REGION: str = "us-east-1"

    # Upload & Retention
    MAX_UPLOAD_SIZE_MB: int = 500
    ALLOWED_VIDEO_EXTENSIONS: List[str] = [".mp4", ".avi"]
    DEFAULT_RETENTION_DAYS: int = 30

    # AI Engine
    YOLO_MODEL_PATH: str = "yolov8n.pt"
    POSE_MODEL_PATH: str = "yolov8n-pose.pt"
    MODEL_DEVICE: str = "auto"
    ENABLE_POSE_ESTIMATION: bool = False

    # CORS
    CORS_ORIGINS: List[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://localhost",
    ]

    # Optional Notification Webhooks / Email (disabled by default, no paid services required)
    ALERT_DISPATCH_MODE: str = "disabled"  # disabled | log | live
    ALERT_EMAIL_ENABLED: bool = False
    ALERT_RECIPIENT_EMAIL: str | None = None
    SMTP_HOST: str | None = None
    SMTP_PORT: int = 587
    SMTP_USER: str | None = None
    SMTP_PASSWORD: str | None = None
    ALERT_FROM_EMAIL: str | None = None
    ALERT_SMS_ENABLED: bool = False
    SMS_WEBHOOK_URL: str | None = None
    ALERT_WHATSAPP_ENABLED: bool = False
    WHATSAPP_WEBHOOK_URL: str | None = None

    # Incident Clip Extraction Buffers (seconds before & after event)
    INCIDENT_CLIP_PRE_SEC: float = 1.5
    INCIDENT_CLIP_POST_SEC: float = 1.5


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    Path(settings.LOCAL_STORAGE_DIR).mkdir(parents=True, exist_ok=True)
    (PROJECT_ROOT / "data").mkdir(parents=True, exist_ok=True)
    return settings
