from __future__ import annotations

from datetime import datetime, timezone
import logging
from pathlib import Path
from typing import Optional

from sqlalchemy import or_
from sqlalchemy.orm import Session

from ai_engine.inference import AnomalyInferencePipeline
from backend.app.core.config import get_settings
from backend.app.models.camera import Camera, Video
from backend.app.models.incident import AnomalyDetection, Incident, Notification
from backend.app.models.processing import ModelVersion, ProcessingJob
from backend.app.services.alerts import (
    alert_manager,
    dispatch_external_alerts,
)
from backend.app.services.clip_extractor import extract_incident_clip_and_thumbnail
from backend.app.services.storage import get_storage_backend
from backend.app.services.video_ingestion import VideoIngestionError, sample_video_frames

logger = logging.getLogger(__name__)


def run_video_processing_pipeline(db: Session, video_id: int, job_id: int) -> None:
    """Execute the full asynchronous CV + Unsupervised Anomaly Detection pipeline for a video."""
    settings = get_settings()
    storage = get_storage_backend()

    video = db.query(Video).filter(Video.id == video_id).first()
    job = db.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
    if not video or not job:
        return

    camera = db.query(Camera).filter(Camera.id == video.camera_id).first()
    if not camera:
        job.status = "failed"
        job.error_message = "Associated camera not found."
        video.status = "failed"
        video.error_message = "Associated camera not found."
        db.commit()
        return

    try:
        job.status = "running"
        job.started_at = datetime.now(timezone.utc)
        job.current_stage = "extracting_frames"
        job.progress_pct = 5.0
        video.status = "processing"
        db.commit()

        local_video_path: Path = storage.resolve_local_path(video.storage_key)

        frames = sample_video_frames(
            local_video_path,
            target_fps=camera.target_fps,
            target_width=camera.resolution_width,
            target_height=camera.resolution_height,
        )
        job.total_frames = len(frames)
        job.current_stage = "loading_model"
        job.progress_pct = 15.0
        db.commit()

        # Find active trained model for this camera/scene first, falling back to global active model
        active_model: Optional[ModelVersion] = (
            db.query(ModelVersion)
            .filter(
                ModelVersion.camera_id == camera.id,
                ModelVersion.is_active == True,  # noqa: E712
                ModelVersion.status == "ready",
            )
            .order_by(ModelVersion.id.desc())
            .first()
        )
        if not active_model:
            active_model = (
                db.query(ModelVersion)
                .filter(
                    ModelVersion.camera_id.is_(None),
                    ModelVersion.is_active == True,  # noqa: E712
                    ModelVersion.status == "ready",
                )
                .order_by(ModelVersion.id.desc())
                .first()
            )
        ckpt_path: Optional[Path] = None
        onnx_path: Optional[Path] = None
        input_size = 64
        if active_model:
            input_size = active_model.input_size
            job.model_version_id = active_model.id
            if active_model.onnx_key and storage.exists(active_model.onnx_key):
                onnx_path = storage.resolve_local_path(active_model.onnx_key)
            if active_model.checkpoint_key and storage.exists(active_model.checkpoint_key):
                ckpt_path = storage.resolve_local_path(active_model.checkpoint_key)
            if not onnx_path and not ckpt_path:
                raise RuntimeError(
                    f"Active model '{active_model.name}' ({active_model.version}) is marked ready "
                    "but its checkpoint file is missing from storage."
                )

        pipeline = AnomalyInferencePipeline(
            checkpoint_path=ckpt_path,
            onnx_path=onnx_path,
            yolo_model_path=settings.YOLO_MODEL_PATH,
            pose_model_path=settings.POSE_MODEL_PATH,
            enable_pose=settings.ENABLE_POSE_ESTIMATION,
            device=settings.MODEL_DEVICE,
            input_size=input_size,
            allow_demo_fallback=True,
        )
        job.inference_mode = pipeline.inference_mode
        job.current_stage = "detecting_and_scoring"
        db.commit()

        def _on_progress(done: int, total: int) -> None:
            if done == total or done % max(1, total // 5) == 0:
                job.frames_processed = done
                job.progress_pct = round(15.0 + 70.0 * (done / max(total, 1)), 1)
                db.commit()

        result = pipeline.process_frames(
            frames,
            anomaly_threshold=camera.anomaly_threshold,
            adaptive_threshold_enabled=camera.adaptive_threshold_enabled,
            min_anomaly_duration_sec=camera.min_anomaly_duration_sec,
            roi_polygons=camera.roi_polygons,
            progress_callback=_on_progress,
        )

        # Persist frame-level anomaly detections and heatmaps
        job.current_stage = "persisting_detections"
        job.progress_pct = 88.0
        db.commit()

        heatmaps: dict[int, bytes] = result["heatmaps"]
        for fr in result["frame_results"]:
            hmap_key: Optional[str] = None
            if fr.frame_index in heatmaps:
                hmap_key = f"heatmaps/cam_{camera.id}/vid_{video.id}_f_{fr.frame_index}.jpg"
                storage.save_bytes(hmap_key, heatmaps[fr.frame_index], content_type="image/jpeg")

            det_row = AnomalyDetection(
                video_id=video.id,
                camera_id=camera.id,
                job_id=job.id,
                frame_index=fr.frame_index,
                timestamp_sec=fr.timestamp_sec,
                frame_score=fr.frame_score,
                smoothed_score=fr.smoothed_score,
                threshold_used=fr.threshold_used,
                is_anomaly=fr.is_anomaly,
                person_count=len(fr.person_scores),
                detections_json=fr.person_scores,
                heatmap_key=hmap_key,
            )
            db.add(det_row)

        db.commit()

        # Create incidents, extract clips, and push WebSocket alerts
        job.current_stage = "generating_incidents"
        job.progress_pct = 94.0
        db.commit()

        for idx, seg in enumerate(result["incidents"], start=1):
            # Prevent duplicate incidents & notifications when re-processing the same video
            existing_inc = (
                db.query(Incident)
                .filter(
                    Incident.video_id == video.id,
                    or_(
                        (
                            (Incident.start_timestamp_sec >= seg.start_timestamp_sec - 0.15)
                            & (Incident.start_timestamp_sec <= seg.start_timestamp_sec + 0.15)
                            & (Incident.end_timestamp_sec >= seg.end_timestamp_sec - 0.15)
                            & (Incident.end_timestamp_sec <= seg.end_timestamp_sec + 0.15)
                        ),
                        (
                            or_(Incident.job_id != job.id, Incident.job_id.is_(None))
                            & (Incident.start_timestamp_sec <= seg.end_timestamp_sec + 0.15)
                            & (Incident.end_timestamp_sec >= seg.start_timestamp_sec - 0.15)
                        ),
                    ),
                )
                .first()
            )
            if existing_inc:
                continue

            clip_key, thumb_key, clip_err = extract_incident_clip_and_thumbnail(
                video_path=local_video_path,
                storage=storage,
                camera_id=camera.id,
                video_id=video.id,
                incident_idx=idx,
                job_id=job.id,
                start_sec=seg.start_timestamp_sec,
                end_sec=seg.end_timestamp_sec,
                peak_bbox=seg.bounding_box,
                pre_buffer_sec=settings.INCIDENT_CLIP_PRE_SEC,
                post_buffer_sec=settings.INCIDENT_CLIP_POST_SEC,
            )
            explanation = seg.explanation
            if clip_err:
                explanation = f"{explanation} [Clip extraction error: {clip_err}]"

            incident = Incident(
                camera_id=camera.id,
                video_id=video.id,
                job_id=job.id,
                start_timestamp_sec=seg.start_timestamp_sec,
                end_timestamp_sec=seg.end_timestamp_sec,
                peak_score=seg.peak_score,
                threshold_used=seg.threshold_used,
                severity=seg.severity,
                status="unreviewed",
                bounding_box=seg.bounding_box,
                explanation=explanation,
                clip_storage_key=clip_key,
                thumbnail_key=thumb_key,
            )
            db.add(incident)
            db.commit()
            db.refresh(incident)

            notif = Notification(
                incident_id=incident.id,
                severity=incident.severity,
                title=f"Anomaly detected on {camera.name}",
                message=(
                    f"{incident.severity.upper()} anomaly ({incident.peak_score:.2f}) "
                    f"at {incident.start_timestamp_sec:.1f}s–{incident.end_timestamp_sec:.1f}s."
                ),
            )
            db.add(notif)
            db.commit()
            db.refresh(notif)

            alert_payload = {
                "type": "new_incident",
                "notification_id": notif.id,
                "incident_id": incident.id,
                "camera_id": camera.id,
                "camera_name": camera.name,
                "severity": incident.severity,
                "peak_score": incident.peak_score,
                "title": notif.title,
                "message": notif.message,
                "inference_mode": result["inference_mode"],
                "created_at": notif.created_at.isoformat(),
            }
            alert_manager.broadcast_sync(alert_payload)
            try:
                dispatch_external_alerts(alert_payload)
            except Exception as exc:
                logger.warning("External alert dispatch error (ignored): %s", exc)

        unique_track_ids = set()
        total_person_detections = 0
        for fr in result["frame_results"]:
            total_person_detections += len(fr.person_scores)
            for ps in fr.person_scores:
                if "track_id" in ps:
                    unique_track_ids.add(ps["track_id"])

        job.status = "completed"
        job.current_stage = "completed"
        job.progress_pct = 100.0
        job.frames_processed = len(frames)
        job.avg_latency_ms = result["avg_latency_ms"]
        job.completed_at = datetime.now(timezone.utc)
        video.status = "completed"
        video.metadata_json = {
            **(video.metadata_json or {}),
            "inference_mode": result["inference_mode"],
            "detector_backend": result["detector_backend"],
            "pose_enabled": result["pose_enabled"],
            "avg_latency_ms": result["avg_latency_ms"],
            "incidents_detected": len(result["incidents"]),
            "sampled_frames_processed": len(frames),
            "unique_track_ids": len(unique_track_ids),
            "total_person_detections": total_person_detections,
        }
        db.commit()

    except VideoIngestionError as exc:
        logger.warning("Video ingestion error for video %s: %s", video_id, exc)
        job.status = "failed"
        job.current_stage = "failed"
        job.error_message = str(exc)
        job.completed_at = datetime.now(timezone.utc)
        video.status = "failed"
        video.error_message = str(exc)
        db.commit()
    except Exception as exc:
        logger.exception("Unexpected pipeline error for video %s", video_id)
        job.status = "failed"
        job.current_stage = "failed"
        job.error_message = f"Processing error: {exc}"
        job.completed_at = datetime.now(timezone.utc)
        video.status = "failed"
        video.error_message = str(exc)
        db.commit()
