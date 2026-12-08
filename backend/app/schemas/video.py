from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict


class ProcessingJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    video_id: int
    celery_task_id: Optional[str] = None
    status: str
    progress_pct: float
    current_stage: str
    frames_processed: int
    total_frames: int
    model_version_id: Optional[int] = None
    inference_mode: str
    avg_latency_ms: Optional[float] = None
    error_message: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime


class VideoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    camera_id: int
    uploaded_by: Optional[int] = None
    filename: str
    storage_key: str
    content_type: str
    file_size_bytes: int
    duration_sec: float
    fps: float
    width: int
    height: int
    frame_count: int
    status: str
    error_message: Optional[str] = None
    metadata_json: Optional[Dict[str, Any]] = None
    expires_at: Optional[datetime] = None
    created_at: datetime
    latest_job: Optional[ProcessingJobOut] = None


class AnomalyDetectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    video_id: int
    camera_id: int
    job_id: int
    frame_index: int
    timestamp_sec: float
    frame_score: float
    smoothed_score: float
    threshold_used: float
    is_anomaly: bool
    person_count: int
    detections_json: Optional[List[Dict[str, Any]]] = None
    heatmap_key: Optional[str] = None
