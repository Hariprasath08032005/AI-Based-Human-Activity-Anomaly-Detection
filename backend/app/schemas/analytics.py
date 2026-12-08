from __future__ import annotations

from typing import Any, Dict, List

from pydantic import BaseModel


class DashboardSummary(BaseModel):
    total_cameras: int
    active_cameras: int
    videos_processed: int
    total_incidents: int
    unreviewed_incidents: int
    true_alerts: int
    false_alarms: int
    active_model_status: str
    recent_alerts: List[Dict[str, Any]]
    anomaly_trends: List[Dict[str, Any]]


class AnalyticsOverview(BaseModel):
    camera_distribution: List[Dict[str, Any]]
    peak_hours: List[Dict[str, Any]]
    false_alarm_stats: Dict[str, Any]
    score_timeline: List[Dict[str, Any]]
    spatial_heatmap_grid: List[List[float]]
    model_metrics: Dict[str, Any]
