from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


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


class CameraOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    location_group: str
    scene_description: Optional[str] = None
    source_type: str
    rtsp_url: Optional[str] = None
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
