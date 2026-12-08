from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Tuple

import numpy as np

from ai_engine.detector import PersonDetection


def _compute_iou(box_a: List[float], box_b: List[float]) -> float:
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b
    ix1 = max(ax1, bx1)
    iy1 = max(ay1, by1)
    ix2 = min(ax2, bx2)
    iy2 = min(ay2, by2)
    iw = max(0.0, ix2 - ix1)
    ih = max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0.0:
        return 0.0
    area_a = max(0.0, (ax2 - ax1) * (ay2 - ay1))
    area_b = max(0.0, (bx2 - bx1) * (by2 - by1))
    union = area_a + area_b - inter
    return inter / union if union > 0.0 else 0.0


@dataclass
class TrackState:
    track_id: int
    bbox: List[float]
    confidence: float
    last_timestamp_sec: float
    velocity: Tuple[float, float] = (0.0, 0.0)
    age_missed: int = 0
    hits: int = 1
    history: List[Tuple[float, float, float]] = field(default_factory=list)

    def predicted_bbox(self, timestamp_sec: float) -> List[float]:
        dt = max(0.0, timestamp_sec - self.last_timestamp_sec)
        vx, vy = self.velocity
        dx, dy = vx * dt, vy * dt
        return [
            self.bbox[0] + dx,
            self.bbox[1] + dy,
            self.bbox[2] + dx,
            self.bbox[3] + dy,
        ]


@dataclass
class TrackedPerson:
    track_id: int
    bbox: List[float]
    confidence: float
    timestamp_sec: float


class ByteTrackTracker:
    """ByteTrack-style two-stage association tracker (ephemeral per-video track IDs).

    No facial recognition, appearance embeddings, or persistent cross-video identity tracking.
    """

    def __init__(
        self,
        high_conf_thresh: float = 0.5,
        low_conf_thresh: float = 0.2,
        iou_threshold: float = 0.25,
        max_age_frames: int = 15,
    ) -> None:
        self.high_conf_thresh = high_conf_thresh
        self.low_conf_thresh = low_conf_thresh
        self.iou_threshold = iou_threshold
        self.max_age_frames = max_age_frames
        self._next_id = 1
        self._tracks: Dict[int, TrackState] = {}

    def reset(self) -> None:
        self._next_id = 1
        self._tracks.clear()

    def _match_detections(
        self,
        track_ids: List[int],
        detections: List[PersonDetection],
        timestamp_sec: float,
    ) -> Tuple[List[Tuple[int, int]], List[int], List[int]]:
        if not track_ids or not detections:
            return [], list(track_ids), list(range(len(detections)))

        iou_matrix = np.zeros((len(track_ids), len(detections)), dtype=np.float32)
        for ti, tid in enumerate(track_ids):
            pred = self._tracks[tid].predicted_bbox(timestamp_sec)
            for di, det in enumerate(detections):
                iou_matrix[ti, di] = _compute_iou(pred, det.bbox)

        matches: List[Tuple[int, int]] = []
        used_tracks = set()
        used_dets = set()

        # Greedy highest-IoU matching
        flat_indices = np.argsort(-iou_matrix, axis=None)
        for flat_idx in flat_indices:
            ti = int(flat_idx // len(detections))
            di = int(flat_idx % len(detections))
            if ti in used_tracks or di in used_dets:
                continue
            if iou_matrix[ti, di] < self.iou_threshold:
                break
            used_tracks.add(ti)
            used_dets.add(di)
            matches.append((track_ids[ti], di))

        unmatched_tracks = [track_ids[i] for i in range(len(track_ids)) if i not in used_tracks]
        unmatched_dets = [i for i in range(len(detections)) if i not in used_dets]
        return matches, unmatched_tracks, unmatched_dets

    def _update_track(self, track_id: int, det: PersonDetection) -> None:
        tr = self._tracks[track_id]
        cx_old = 0.5 * (tr.bbox[0] + tr.bbox[2])
        cy_old = 0.5 * (tr.bbox[1] + tr.bbox[3])
        cx_new = 0.5 * (det.bbox[0] + det.bbox[2])
        cy_new = 0.5 * (det.bbox[1] + det.bbox[3])
        dt = max(1e-3, det.timestamp_sec - tr.last_timestamp_sec)
        vx = 0.6 * ((cx_new - cx_old) / dt) + 0.4 * tr.velocity[0]
        vy = 0.6 * ((cy_new - cy_old) / dt) + 0.4 * tr.velocity[1]

        tr.bbox = list(det.bbox)
        tr.confidence = det.confidence
        tr.last_timestamp_sec = det.timestamp_sec
        tr.velocity = (vx, vy)
        tr.age_missed = 0
        tr.hits += 1
        tr.history.append((cx_new, cy_new, det.timestamp_sec))
        if len(tr.history) > 30:
            tr.history.pop(0)

    def update(
        self, detections: List[PersonDetection], timestamp_sec: float
    ) -> List[TrackedPerson]:
        high_dets = [d for d in detections if d.confidence >= self.high_conf_thresh]
        low_dets = [
            d for d in detections if self.low_conf_thresh <= d.confidence < self.high_conf_thresh
        ]

        active_track_ids = list(self._tracks.keys())
        # Stage 1: match high-confidence detections
        matches_high, unmatched_track_ids, unmatched_high_idx = self._match_detections(
            active_track_ids, high_dets, timestamp_sec
        )
        for tid, di in matches_high:
            self._update_track(tid, high_dets[di])

        # Stage 2: match remaining tracks against low-confidence detections (ByteTrack core idea)
        matches_low, still_unmatched_tracks, _ = self._match_detections(
            unmatched_track_ids, low_dets, timestamp_sec
        )
        for tid, di in matches_low:
            self._update_track(tid, low_dets[di])

        # Age unmatched tracks
        for tid in still_unmatched_tracks:
            self._tracks[tid].age_missed += 1
            if self._tracks[tid].age_missed > self.max_age_frames:
                del self._tracks[tid]

        # Initialize new tracks from unmatched high-confidence detections
        for di in unmatched_high_idx:
            det = high_dets[di]
            tid = self._next_id
            self._next_id += 1
            cx = 0.5 * (det.bbox[0] + det.bbox[2])
            cy = 0.5 * (det.bbox[1] + det.bbox[3])
            self._tracks[tid] = TrackState(
                track_id=tid,
                bbox=list(det.bbox),
                confidence=det.confidence,
                last_timestamp_sec=det.timestamp_sec,
                history=[(cx, cy, det.timestamp_sec)],
            )

        output: List[TrackedPerson] = []
        for tid, tr in self._tracks.items():
            if tr.age_missed == 0:
                output.append(
                    TrackedPerson(
                        track_id=tid,
                        bbox=list(tr.bbox),
                        confidence=tr.confidence,
                        timestamp_sec=timestamp_sec,
                    )
                )
        return output
