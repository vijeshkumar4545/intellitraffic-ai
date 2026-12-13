"""Lightweight IoU-based multi-object vehicle tracker."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np

from .base import Detection


def _centroid(bbox: Tuple[float, float, float, float]) -> Tuple[float, float]:
    return ((bbox[0] + bbox[2]) * 0.5, (bbox[1] + bbox[3]) * 0.5)


def _compute_iou_matrix(
    boxes_a: np.ndarray, boxes_b: np.ndarray
) -> np.ndarray:
    """Compute pairwise IoU matrix of shape (len(boxes_a), len(boxes_b))."""
    area_a = np.maximum(0.0, boxes_a[:, 2] - boxes_a[:, 0]) * np.maximum(
        0.0, boxes_a[:, 3] - boxes_a[:, 1]
    )
    area_b = np.maximum(0.0, boxes_b[:, 2] - boxes_b[:, 0]) * np.maximum(
        0.0, boxes_b[:, 3] - boxes_b[:, 1]
    )

    xx1 = np.maximum(boxes_a[:, None, 0], boxes_b[None, :, 0])
    yy1 = np.maximum(boxes_a[:, None, 1], boxes_b[None, :, 1])
    xx2 = np.minimum(boxes_a[:, None, 2], boxes_b[None, :, 2])
    yy2 = np.minimum(boxes_a[:, None, 3], boxes_b[None, :, 3])

    inter_w = np.maximum(0.0, xx2 - xx1)
    inter_h = np.maximum(0.0, yy2 - yy1)
    inter = inter_w * inter_h

    union = area_a[:, None] + area_b[None, :] - inter
    return np.where(union > 1e-6, inter / union, 0.0)


@dataclass
class VehicleTrack:
    """State of a uniquely tracked vehicle across frames."""

    track_id: int
    bbox: Tuple[float, float, float, float]
    category: str
    confidence: float
    peak_confidence: float
    first_seen_frame: int
    last_seen_frame: int
    first_seen_time: float
    last_seen_time: float
    hits: int = 1
    time_since_update: int = 0
    previous_centroid: Optional[Tuple[float, float]] = None
    current_centroid: Tuple[float, float] = field(init=False)
    category_scores: Dict[str, float] = field(default_factory=dict)
    counted: bool = False
    direction: str = "unknown"
    crossed_frame: Optional[int] = None
    crossed_time: Optional[float] = None

    def __post_init__(self) -> None:
        self.current_centroid = _centroid(self.bbox)
        self.category_scores[self.category] = self.confidence

    def update(
        self,
        det: Detection,
        frame_idx: int,
        timestamp_sec: float,
    ) -> None:
        self.previous_centroid = self.current_centroid
        self.bbox = det.bbox
        self.current_centroid = _centroid(det.bbox)
        self.confidence = det.confidence
        if det.confidence > self.peak_confidence:
            self.peak_confidence = det.confidence
        self.hits += 1
        self.time_since_update = 0
        self.last_seen_frame = frame_idx
        self.last_seen_time = timestamp_sec

        # Confidence-weighted category voting prevents single-frame flicker
        self.category_scores[det.category] = (
            self.category_scores.get(det.category, 0.0) + det.confidence
        )
        self.category = max(
            self.category_scores.items(), key=lambda item: item[1]
        )[0]


class IoUVehicleTracker:
    """Greedy IoU + fallback centroid distance tracker tuned for CPU speed."""

    def __init__(
        self,
        iou_threshold: float = 0.25,
        max_age: int = 10,
        max_centroid_dist_ratio: float = 1.6,
    ) -> None:
        self.iou_threshold = iou_threshold
        self.max_age = max_age
        self.max_centroid_dist_ratio = max_centroid_dist_ratio
        self._next_id = 1
        self.active_tracks: List[VehicleTrack] = []
        self.retired_tracks: List[VehicleTrack] = []

    def update(
        self,
        detections: List[Detection],
        frame_idx: int,
        timestamp_sec: float,
    ) -> List[VehicleTrack]:
        """Match detections to active tracks and return currently visible tracks."""
        if not self.active_tracks:
            for det in detections:
                self._create_track(det, frame_idx, timestamp_sec)
            return list(self.active_tracks)

        if not detections:
            self._age_unmatched_tracks(set())
            return []

        track_boxes = np.array([t.bbox for t in self.active_tracks], dtype=np.float32)
        det_boxes = np.array([d.bbox for d in detections], dtype=np.float32)
        iou_matrix = _compute_iou_matrix(track_boxes, det_boxes)

        matched_tracks = set()
        matched_dets = set()

        # Primary pass: greedy IoU matching sorted highest IoU first
        candidates: List[Tuple[float, int, int]] = []
        for t_idx in range(len(self.active_tracks)):
            for d_idx in range(len(detections)):
                iou = float(iou_matrix[t_idx, d_idx])
                if iou >= self.iou_threshold:
                    candidates.append((iou, t_idx, d_idx))
        candidates.sort(key=lambda item: item[0], reverse=True)

        for _, t_idx, d_idx in candidates:
            if t_idx in matched_tracks or d_idx in matched_dets:
                continue
            matched_tracks.add(t_idx)
            matched_dets.add(d_idx)
            self.active_tracks[t_idx].update(
                detections[d_idx], frame_idx, timestamp_sec
            )

        # Secondary pass: centroid proximity for fast vehicles across skipped frames
        unmatched_t = [
            i for i in range(len(self.active_tracks)) if i not in matched_tracks
        ]
        unmatched_d = [
            j for j in range(len(detections)) if j not in matched_dets
        ]
        if unmatched_t and unmatched_d:
            dist_candidates: List[Tuple[float, int, int]] = []
            for t_idx in unmatched_t:
                track = self.active_tracks[t_idx]
                tx, ty = track.current_centroid
                diag = max(
                    20.0,
                    float(
                        np.hypot(
                            track.bbox[2] - track.bbox[0],
                            track.bbox[3] - track.bbox[1],
                        )
                    ),
                )
                max_dist = diag * self.max_centroid_dist_ratio
                for d_idx in unmatched_d:
                    dx, dy = _centroid(detections[d_idx].bbox)
                    dist = float(np.hypot(dx - tx, dy - ty))
                    if dist <= max_dist:
                        dist_candidates.append((dist, t_idx, d_idx))
            dist_candidates.sort(key=lambda item: item[0])
            for _, t_idx, d_idx in dist_candidates:
                if t_idx in matched_tracks or d_idx in matched_dets:
                    continue
                matched_tracks.add(t_idx)
                matched_dets.add(d_idx)
                self.active_tracks[t_idx].update(
                    detections[d_idx], frame_idx, timestamp_sec
                )

        self._age_unmatched_tracks(matched_tracks)

        for d_idx in range(len(detections)):
            if d_idx not in matched_dets:
                self._create_track(detections[d_idx], frame_idx, timestamp_sec)

        return [t for t in self.active_tracks if t.time_since_update == 0]

    def _create_track(
        self, det: Detection, frame_idx: int, timestamp_sec: float
    ) -> VehicleTrack:
        track = VehicleTrack(
            track_id=self._next_id,
            bbox=det.bbox,
            category=det.category,
            confidence=det.confidence,
            peak_confidence=det.confidence,
            first_seen_frame=frame_idx,
            last_seen_frame=frame_idx,
            first_seen_time=timestamp_sec,
            last_seen_time=timestamp_sec,
        )
        self._next_id += 1
        self.active_tracks.append(track)
        return track

    def _age_unmatched_tracks(self, matched_indices: set[int]) -> None:
        still_active: List[VehicleTrack] = []
        for idx, track in enumerate(self.active_tracks):
            if idx not in matched_indices:
                track.time_since_update += 1
            if track.time_since_update <= self.max_age:
                still_active.append(track)
            else:
                self.retired_tracks.append(track)
        self.active_tracks = still_active

    def get_all_tracks(self) -> List[VehicleTrack]:
        """Return every track observed over the video lifecycle."""
        all_tracks = self.retired_tracks + self.active_tracks
        all_tracks.sort(key=lambda t: t.track_id)
        return all_tracks
