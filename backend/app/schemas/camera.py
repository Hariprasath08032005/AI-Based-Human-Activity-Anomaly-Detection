from __future__ import annotations

from datetime import datetime
from typing import List, Optional
from urllib.parse import urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def mask_rtsp_credentials(url: Optional[str]) -> Optional[str]:
    """Mask embedded username/password in an RTSP/ONVIF URL before returning or logging."""
    if not url:
        return None
    try:
        parts = urlsplit(url.strip())
        if parts.username or parts.password:
            host_part = parts.hostname or ""
            if parts.port:
                host_part = f"{host_part}:{parts.port}"
            netloc = f"***:***@{host_part}"
            return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))
        return url.strip()
    except Exception:
        return "rtsp://***"


def _validate_roi_polygons(
    polygons: Optional[List[List[List[float]]]],
) -> Optional[List[List[List[float]]]]:
    if polygons is None:
        return None
    for idx, poly in enumerate(polygons):
        if len(poly) < 3:
            raise ValueError(f"ROI polygon #{idx + 1} must have at least 3 points.")
        for pt in poly:
            if len(pt) != 2:
                raise ValueError("Each ROI point must be an [x, y] pair.")
            x, y = float(pt[0]), float(pt[1])
            if x < 0.0 or y < 0.0 or x > 10000.0 or y > 10000.0:
                raise ValueError("ROI coordinates must be non-negative and within valid bounds.")
    return polygons


def _validate_stream_url(url: Optional[str]) -> Optional[str]:
    if url is None or not url.strip():
        return None
    cleaned = url.strip()
    lower = cleaned.lower()
    if not lower.startswith(("rtsp://", "rtsps://", "http://", "https://")):
        raise ValueError("Stream URL must start with rtsp://, rtsps://, http://, or https://.")
    return cleaned


class CameraCreate(BaseModel):
    name: str = Field(min_length=2, max_length=128)
    location_group: str = Field(default="Default Zone", max_length=128)
    scene_description: Optional[str] = None
    source_type: str = Field(default="upload", pattern="^(upload|rtsp)$")
    rtsp_url: Optional[str] = Field(default=None, max_length=512)
    target_fps: float = Field(default=5.0, ge=0.5, le=30.0)
    resolution_width: int = Field(default=640, ge=160, le=1920)
    resolution_height: int = Field(default=360, ge=120, le=1080)
    roi_polygons: Optional[List[List[List[float]]]] = None
    anomaly_threshold: float = Field(default=0.65, ge=0.05, le=1.0)
    adaptive_threshold_enabled: bool = True
    min_anomaly_duration_sec: float = Field(default=1.0, ge=0.0, le=30.0)
    retention_days: int = Field(default=30, ge=1, le=365)
    is_active: bool = True

    @field_validator("roi_polygons")
    @classmethod
    def check_roi(cls, v):
        return _validate_roi_polygons(v)

    @field_validator("rtsp_url")
    @classmethod
    def check_rtsp(cls, v):
        return _validate_stream_url(v)

    @model_validator(mode="after")
    def check_rtsp_required(self):
        if self.source_type == "rtsp" and not self.rtsp_url:
            raise ValueError("rtsp_url is required when source_type is 'rtsp'.")
        return self


class CameraUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=128)
    location_group: Optional[str] = Field(default=None, max_length=128)
    scene_description: Optional[str] = None
    source_type: Optional[str] = Field(default=None, pattern="^(upload|rtsp)$")
    rtsp_url: Optional[str] = Field(default=None, max_length=512)
    target_fps: Optional[float] = Field(default=None, ge=0.5, le=30.0)
    resolution_width: Optional[int] = Field(default=None, ge=160, le=1920)
    resolution_height: Optional[int] = Field(default=None, ge=120, le=1080)
    roi_polygons: Optional[List[List[List[float]]]] = None
    anomaly_threshold: Optional[float] = Field(default=None, ge=0.05, le=1.0)
    adaptive_threshold_enabled: Optional[bool] = None
    min_anomaly_duration_sec: Optional[float] = Field(default=None, ge=0.0, le=30.0)
    retention_days: Optional[int] = Field(default=None, ge=1, le=365)
    is_active: Optional[bool] = None

    @field_validator("roi_polygons")
    @classmethod
    def check_roi(cls, v):
        return _validate_roi_polygons(v)

    @field_validator("rtsp_url")
    @classmethod
    def check_rtsp(cls, v):
        return _validate_stream_url(v)


class CameraOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    location_group: str
    scene_description: Optional[str] = None
    source_type: str
    rtsp_url_masked: Optional[str] = None
    has_rtsp_url: bool = False
    target_fps: float
    resolution_width: int
    resolution_height: int
    roi_polygons: Optional[List[List[List[float]]]] = None
    anomaly_threshold: float
    adaptive_threshold_enabled: bool
    min_anomaly_duration_sec: float
    retention_days: int
    is_active: bool
    created_at: datetime
    updated_at: datetime


class CameraStreamStatusOut(BaseModel):
    camera_id: int
    source_type: str
    reachable: bool
    status: str  # online | unreachable | not_applicable
    detail: str
    checked_at: datetime
