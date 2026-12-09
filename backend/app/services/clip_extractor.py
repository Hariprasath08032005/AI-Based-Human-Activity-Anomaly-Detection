from __future__ import annotations

import logging
from pathlib import Path
import tempfile
from typing import Any, Dict, Optional, Tuple

import cv2

from backend.app.services.storage import StorageBackend

logger = logging.getLogger(__name__)


def extract_incident_clip_and_thumbnail(
    *,
    video_path: Path,
    storage: StorageBackend,
    camera_id: int,
    video_id: int,
    incident_idx: int,
    start_sec: float,
    end_sec: float,
    job_id: Optional[int] = None,
    peak_bbox: Optional[Dict[str, Any]] = None,
    pre_buffer_sec: float = 1.5,
    post_buffer_sec: float = 1.5,
) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """Extract an MP4 clip around the incident window and a JPEG thumbnail.

    Returns (clip_key, thumb_key, error_message). Never raises on extraction failure
    so the incident record itself is always preserved.
    """
    try:
        cap = cv2.VideoCapture(str(video_path))
    except Exception as exc:
        return None, None, f"Failed to open source video: {exc}"

    if not cap.isOpened():
        return None, None, "Source video could not be opened for clip extraction."

    clip_key: Optional[str] = None
    thumb_key: Optional[str] = None
    job_tag = f"job_{job_id}_" if job_id is not None else ""
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 10.0)
        if fps <= 0.0 or fps > 120.0:
            fps = 10.0
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 640)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 360)
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        duration_sec = (total_frames / fps) if total_frames > 0 else max(end_sec + post_buffer_sec, 1.0)

        win_start = max(0.0, start_sec - max(0.0, pre_buffer_sec))
        win_end = min(duration_sec, max(win_start + 0.5, end_sec + max(0.0, post_buffer_sec)))
        start_frame = max(0, int(win_start * fps))
        end_frame = max(start_frame, int(win_end * fps))
        if total_frames > 0:
            end_frame = min(end_frame, total_frames - 1)
        mid_frame = max(start_frame, min(end_frame, int(((start_sec + end_sec) * 0.5) * fps)))

        cap.set(cv2.CAP_PROP_POS_FRAMES, start_frame)
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_clip = Path(tmpdir) / f"incident_{video_id}_{job_tag}{incident_idx}.mp4"
            fourcc = cv2.VideoWriter_fourcc(*"mp4v")
            writer = cv2.VideoWriter(str(tmp_clip), fourcc, fps, (width, height))
            if not writer.isOpened():
                writer.release()
                return None, None, "VideoWriter failed to initialize for clip extraction."

            thumb_saved = False
            frames_written = 0
            cur = start_frame
            while cur <= end_frame:
                ok, frame = cap.read()
                if not ok or frame is None:
                    break
                if (frame.shape[1], frame.shape[0]) != (width, height):
                    frame = cv2.resize(frame, (width, height))

                annotated = frame.copy()
                if peak_bbox and all(k in peak_bbox for k in ("x1", "y1", "x2", "y2")):
                    cv2.rectangle(
                        annotated,
                        (int(peak_bbox["x1"]), int(peak_bbox["y1"])),
                        (int(peak_bbox["x2"]), int(peak_bbox["y2"])),
                        (0, 69, 255),
                        2,
                    )

                writer.write(annotated)
                frames_written += 1
                if not thumb_saved and cur >= mid_frame:
                    ok_img, buf = cv2.imencode(".jpg", annotated)
                    if ok_img:
                        t_key = f"thumbnails/cam_{camera_id}/vid_{video_id}_{job_tag}inc_{incident_idx}.jpg"
                        storage.save_bytes(t_key, buf.tobytes(), content_type="image/jpeg")
                        thumb_key = t_key
                        thumb_saved = True
                cur += 1
            writer.release()

            if frames_written == 0 or not tmp_clip.exists() or tmp_clip.stat().st_size == 0:
                return None, thumb_key, "No frames could be written to incident clip."

            c_key = f"clips/cam_{camera_id}/vid_{video_id}_{job_tag}inc_{incident_idx}.mp4"
            storage.save_file(c_key, tmp_clip, content_type="video/mp4")
            clip_key = c_key

        return clip_key, thumb_key, None
    except Exception as exc:
        logger.warning("Clip extraction failed for video %s incident %s: %s", video_id, incident_idx, exc)
        return None, thumb_key, str(exc)
    finally:
        cap.release()
