from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class IncidentFeedbackCreate(BaseModel):
    decision: str = Field(pattern="^(true_alert|false_alarm)$")
    notes: Optional[str] = Field(default=None, max_length=2000)
    suggested_threshold: Optional[float] = Field(default=None, ge=0.05, le=1.0)


class IncidentFeedbackOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    incident_id: int
    user_id: Optional[int] = None
    reviewer_username: Optional[str] = None
    decision: str
    notes: Optional[str] = None
    suggested_threshold: Optional[float] = None
    created_at: datetime


class IncidentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    camera_id: int
    camera_name: Optional[str] = None
    video_id: int
    job_id: Optional[int] = None
    start_timestamp_sec: float
    end_timestamp_sec: float
    peak_score: float
    threshold_used: float
    severity: str
    status: str
    bounding_box: Optional[Dict[str, Any]] = None
    explanation: str
    clip_storage_key: Optional[str] = None
    thumbnail_key: Optional[str] = None
    reviewed_by: Optional[int] = None
    reviewed_by_username: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    created_at: datetime
    feedback_items: List[IncidentFeedbackOut] = []


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    incident_id: int
    severity: str
    title: str
    message: str
    is_acknowledged: bool
    acknowledged_by: Optional[int] = None
    acknowledged_at: Optional[datetime] = None
    created_at: datetime
