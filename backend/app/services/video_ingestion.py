from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, List, Tuple

import cv2
import numpy as np

from backend.app.services.storage import StorageBackend


class VideoIngestionError(Exception):
    """Raised when a video file is corrupted, unreadable, or unsupported."""


@dataclass
class VideoMetadata:
    duration_sec: float
    fps: float
    width: int
    height: int
    frame_count: int


def inspect_video_metadata(video_path: str | Path) -> VideoMetadata:
    path = Path(video_path)
    if not path.exists() or path.stat().st_size == 0:
        raise VideoIngestionError("Video file is empty or does not exist.")

    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        cap.release()
        raise VideoIngestionError("Unable to open video container; format may be unsupported or corrupted.")

    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)

        # Verify at least one readable frame
        ok, first_frame = cap.read()
        if not ok or first_frame is None:
            raise VideoIngestionError("Video contains no decodable frames.")

        if width <= 0 or height <= 0:
            height, width = first_frame.shape[:2]

        if fps <= 0.0 or fps > 240.0:
            fps = 15.0

        if frame_count <= 0:
            # Count frames manually for containers lacking header frame count
            count = 1
            while True:
                ok, _ = cap.read()
                if not ok:
                    break
                count += 1
            frame_count = count

        duration_sec = round(frame_count / fps, 3) if fps > 0 else 0.0
        return VideoMetadata(
            duration_sec=duration_sec,
            fps=round(fps, 3),
            width=width,
            height=height,
            frame_count=frame_count,
        )
    finally:
        cap.release()


def sample_video_frames(
    video_path: str | Path,
    *,
    target_fps: float = 5.0,
    target_width: int = 640,
    target_height: int = 360,
    max_frames: int = 1800,
) -> List[Tuple[int, float, np.ndarray]]:
    """Sample frames from a video file at target_fps and resize to configured resolution."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise VideoIngestionError("Failed to open video for frame extraction.")

    try:
        src_fps = float(cap.get(cv2.CAP_PROP_FPS) or 15.0)
        if src_fps <= 0.0 or src_fps > 240.0:
            src_fps = 15.0
        step = max(1, int(round(src_fps / max(0.5, target_fps))))

        sampled: List[Tuple[int, float, np.ndarray]] = []
        raw_idx = 0
        consecutive_failures = 0

        while len(sampled) < max_frames:
            ok, frame = cap.read()
            if not ok:
                consecutive_failures += 1
                # Handle occasional missing/corrupted frame gracefully unless stream ended
                total_hint = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
                if total_hint > 0 and raw_idx < total_hint - 1 and consecutive_failures <= 3:
                    raw_idx += 1
                    continue
                break

            consecutive_failures = 0
            if raw_idx % step == 0:
                resized = cv2.resize(
                    frame,
                    (target_width, target_height),
                    interpolation=cv2.INTER_AREA,
                )
                ts = round(raw_idx / src_fps, 3)
                sampled.append((raw_idx, ts, resized))
            raw_idx += 1

        if not sampled:
            raise VideoIngestionError("No valid frames could be extracted from the video.")
        return sampled
    finally:
        cap.release()


class RTSPStreamIngestor:
    """Separate RTSP camera stream reader module for live surveillance integration."""

    def __init__(
        self,
        rtsp_url: str,
        target_fps: float = 5.0,
        target_width: int = 640,
        target_height: int = 360,
    ) -> None:
        self.rtsp_url = rtsp_url
        self.target_fps = target_fps
        self.target_width = target_width
        self.target_height = target_height

    def stream_frames(self, max_frames: int = 100) -> Iterator[Tuple[int, float, np.ndarray]]:
        cap = cv2.VideoCapture(self.rtsp_url)
        if not cap.isOpened():
            raise VideoIngestionError(f"Unable to connect to RTSP stream: {self.rtsp_url}")
        try:
            src_fps = float(cap.get(cv2.CAP_PROP_FPS) or 15.0)
            step = max(1, int(round(src_fps / max(0.5, self.target_fps))))
            idx = 0
            yielded = 0
            while yielded < max_frames:
                ok, frame = cap.read()
                if not ok or frame is None:
                    break
                if idx % step == 0:
                    resized = cv2.resize(
                        frame, (self.target_width, self.target_height), interpolation=cv2.INTER_AREA
                    )
                    yield (idx, round(idx / max(src_fps, 1.0), 3), resized)
                    yielded += 1
                idx += 1
        finally:
            cap.release()


def probe_rtsp_stream(rtsp_url: str) -> Tuple[bool, str]:
    """Attempt a real OpenCV connection to an RTSP/ONVIF stream without logging credentials."""
    cap = None
    try:
        cap = cv2.VideoCapture(rtsp_url)
        if not cap.isOpened():
            return False, "Unable to open live RTSP/ONVIF stream."
        ok, frame = cap.read()
        if not ok or frame is None:
            return False, "Connected to stream endpoint, but no video frame was received."
        h, w = frame.shape[:2]
        return True, f"Stream online ({w}x{h} frame received)."
    except Exception:
        return False, "Stream connection probe failed."
    finally:
        if cap is not None:
            cap.release()


_BROWSER_SAFE_H264_FOURCCS = {"avc1", "h264", "H264", "x264", "X264", "hev1", "hvc1"}


def ensure_browser_playable_video(
    source_path: Path,
    storage: StorageBackend,
    cache_key: str,
) -> Tuple[Path, str]:
    """Return a browser-playable video path and MIME type.

    HTML5 <video> in Chrome/Edge/Firefox cannot decode MPEG-4 Part 2 ('mp4v'/'FMP4')
    or AVI containers. When the source is not H.264/HEVC, transcode and cache a
    VP8 WebM preview so <video> playback and scrubbing work reliably.
    """
    cap = cv2.VideoCapture(str(source_path))
    if not cap.isOpened():
        return source_path, "video/mp4"

    try:
        fc = int(cap.get(cv2.CAP_PROP_FOURCC))
        fourcc_str = "".join(chr((fc >> (8 * i)) & 0xFF) for i in range(4))
        if source_path.suffix.lower() == ".mp4" and fourcc_str in _BROWSER_SAFE_H264_FOURCCS:
            return source_path, "video/mp4"

        if storage.exists(cache_key):
            return storage.resolve_local_path(cache_key), "video/webm"

        fps = float(cap.get(cv2.CAP_PROP_FPS) or 10.0)
        if fps <= 0.0 or fps > 120.0:
            fps = 10.0
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 640)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 360)

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_webm = Path(tmpdir) / "preview.webm"
            writer = cv2.VideoWriter(
                str(tmp_webm),
                cv2.VideoWriter_fourcc(*"VP80"),
                fps,
                (width, height),
            )
            if not writer.isOpened():
                writer.release()
                return source_path, "video/mp4"
            written = 0
            while True:
                ok, frame = cap.read()
                if not ok or frame is None:
                    break
                if (frame.shape[1], frame.shape[0]) != (width, height):
                    frame = cv2.resize(frame, (width, height))
                writer.write(frame)
                written += 1
            writer.release()

            if written > 0 and tmp_webm.exists() and tmp_webm.stat().st_size > 0:
                storage.save_file(cache_key, tmp_webm, content_type="video/webm")
                return storage.resolve_local_path(cache_key), "video/webm"
        return source_path, "video/mp4"
    finally:
        cap.release()
