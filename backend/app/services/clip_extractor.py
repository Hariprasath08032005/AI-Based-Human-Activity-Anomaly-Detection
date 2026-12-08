from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional, Tuple
import tempfile

import cv2

from backend.app.services.storage import StorageBackend


def extract_incident_clip_and_thumbnail(
    *,
    video_path: Path,
    storage: StorageBackend,
    camera_id: int,
    video_id: int,
    incident_idx: int,
    start_sec: float,
    end_sec: float,
    peak_bbox: Optional[Dict[str, Any]] = None,
    pre_buffer_sec: float = 1.5,
    post_buffer_sec: float = 1.5,
) -> Tuple[Optional[str], Optional[str]]:
    """Extract an MP4 clip around the incident window and a JPEG thumbnail with bounding box."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return None, None

    clip_key: Optional[str] = None
    thumb_key: Optional[str] = None
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 10.0)
        if fps <= 0.0 or fps > 120.0:
            fps = 10.0
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 640)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 360)

        win_start = max(0.0, start_sec - pre_buffer_sec)
        win_end = max(win_start + 0.5, end_sec + post_buffer_sec)
        start_frame = int(win_start * fps)
        end_frame = int(win_end * fps)
        mid_frame = int(((start_sec + end_sec) * 0.5) * fps)

        cap.set(cv2.CAP_PROP_POS_FRAMES, start_frame)
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_clip = Path(tmpdir) / f"incident_{video_id}_{incident_idx}.mp4"
            fourcc = cv2.VideoWriter_fourcc(*"mp4v")
            writer = cv2.VideoWriter(str(tmp_clip), fourcc, fps, (width, height))

            thumb_saved = False
            cur = start_frame
            while cur <= end_frame:
                ok, frame = cap.read()
                if not ok or frame is None:
                    break
                if (frame.shape[1], frame.shape[0]) != (width, height):
                    frame = cv2.resize(frame, (width, height))

                annotated = frame.copy()
                if peak_bbox and all(k in peak_bbox for k in ("x1", "y1", "x2", "y2")):
                    # Scale bbox if video resolution differs from processing resolution
                    cv2.rectangle(
                        annotated,
                        (int(peak_bbox["x1"]), int(peak_bbox["y1"])),
                        (int(peak_bbox["x2"]), int(peak_bbox["y2"])),
                        (0, 69, 255),
                        2,
                    )

                writer.write(annotated)
                if not thumb_saved and cur >= mid_frame:
                    ok_img, buf = cv2.imencode(".jpg", annotated)
                    if ok_img:
                        t_key = f"thumbnails/cam_{camera_id}/vid_{video_id}_inc_{incident_idx}.jpg"
                        storage.save_bytes(t_key, buf.tobytes(), content_type="image/jpeg")
                        thumb_key = t_key
                        thumb_saved = True
                cur += 1
            writer.release()

            if tmp_clip.exists() and tmp_clip.stat().st_size > 0:
                c_key = f"clips/cam_{camera_id}/vid_{video_id}_inc_{incident_idx}.mp4"
                storage.save_file(c_key, tmp_clip, content_type="video/mp4")
                clip_key = c_key

        return clip_key, thumb_key
    finally:
        cap.release()
