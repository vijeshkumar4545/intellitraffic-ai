"""End-to-end CPU-optimized video processing pipeline for traffic analytics."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np

from .base import BaseDetector, VEHICLE_CATEGORIES
from .counter import LineCrossingCounter
from .density import DensitySnapshot, TrafficDensityEstimator
from .tracker import IoUVehicleTracker, VehicleTrack

logger = logging.getLogger(__name__)

# Distinct BGR colors per vehicle category for clear dark/daylight readability
CATEGORY_COLORS: Dict[str, Tuple[int, int, int]] = {
    "car": (245, 190, 66),        # Electric cyan-blue
    "motorcycle": (129, 185, 16), # Emerald
    "bus": (246, 130, 59),        # Vivid blue-violet / indigo
    "truck": (68, 68, 239),       # Coral red
    "bicycle": (11, 158, 245),    # Amber
}

DENSITY_COLORS: Dict[str, Tuple[int, int, int]] = {
    "low": (129, 185, 16),        # Green
    "medium": (11, 158, 245),     # Amber
    "high": (68, 68, 239),        # Red
}


@dataclass
class SampledTrafficRecord:
    """Periodic traffic & density sample (avoiding per-frame SQLite bloat)."""

    frame_number: int
    timestamp_offset_seconds: float
    active_vehicles_count: int
    occupancy_ratio: float
    density_score: float
    density_level: str
    car_count: int
    motorcycle_count: int
    bus_count: int
    truck_count: int
    bicycle_count: int


@dataclass
class PipelineConfig:
    """Runtime configuration passed to TrafficVideoProcessor."""

    conf_threshold: float = 0.35
    nms_threshold: float = 0.45
    frame_skip: int = 2
    max_output_width: int = 960
    line_y_ratio: float = 0.60
    direction_mode: str = "both"
    low_max_vehicles: int = 5
    medium_max_vehicles: int = 12
    medium_occupancy_threshold: float = 0.12
    high_occupancy_threshold: float = 0.25


@dataclass
class PipelineResult:
    """Aggregated output from processing a single video."""

    cancelled: bool
    total_frames: int
    processed_frames: int
    video_fps: float
    video_duration_seconds: float
    analysis_duration_seconds: float
    processing_fps: float
    output_video_path: str
    total_vehicles: int
    category_counts: Dict[str, int]
    inbound_count: int
    outbound_count: int
    average_density_score: float
    peak_density_score: float
    overall_density_level: str
    high_density_events: int
    sampled_records: List[SampledTrafficRecord] = field(default_factory=list)
    tracks: List[VehicleTrack] = field(default_factory=list)
    high_density_timestamps: List[Tuple[float, int, float]] = field(default_factory=list)


def _open_browser_video_writer(
    output_base_path: Path, fps: float, width: int, height: int
) -> Tuple[cv2.VideoWriter, Path]:
    """Open a VideoWriter prioritizing browser-playable WebM VP8, then MP4 mp4v."""
    output_base_path.parent.mkdir(parents=True, exist_ok=True)
    candidates = [
        (output_base_path.with_suffix(".webm"), "VP80"),
        (output_base_path.with_suffix(".mp4"), "mp4v"),
    ]
    for path, fourcc_str in candidates:
        writer = cv2.VideoWriter(
            str(path),
            cv2.VideoWriter_fourcc(*fourcc_str),
            fps,
            (width, height),
        )
        if writer.isOpened():
            return writer, path
        writer.release()
    raise RuntimeError("Failed to initialize any OpenCV VideoWriter codec.")


def _draw_annotations(
    frame: np.ndarray,
    tracks: List[VehicleTrack],
    counter: LineCrossingCounter,
    density: DensitySnapshot,
    fallback_counts: Dict[str, int],
) -> np.ndarray:
    """Render bounding boxes, tracking IDs, virtual line, and compact HUD."""
    annotated = frame.copy()
    p1, p2 = counter.line_endpoints
    cv2.line(annotated, p1, p2, (0, 215, 255), 2, cv2.LINE_AA)
    cv2.putText(
        annotated,
        f"COUNT LINE ({counter.direction_mode.upper()})",
        (14, max(24, p1[1] - 8)),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.5,
        (0, 215, 255),
        1,
        cv2.LINE_AA,
    )

    for track in tracks:
        x1, y1, x2, y2 = [int(round(v)) for v in track.bbox]
        color = CATEGORY_COLORS.get(track.category, (200, 200, 200))
        thickness = 2 if not track.counted else 3
        cv2.rectangle(annotated, (x1, y1), (x2, y2), color, thickness)

        label = f"#{track.track_id} {track.category.upper()} {track.confidence:.2f}"
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.45, 1)
        ty = max(th + 6, y1)
        cv2.rectangle(
            annotated,
            (x1, ty - th - 6),
            (x1 + tw + 8, ty),
            color,
            -1,
        )
        cv2.putText(
            annotated,
            label,
            (x1 + 4, ty - 4),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            (15, 15, 15),
            1,
            cv2.LINE_AA,
        )
        cx, cy = int(round(track.current_centroid[0])), int(
            round(track.current_centroid[1])
        )
        cv2.circle(annotated, (cx, cy), 3, color, -1)

    # Compact translucent HUD bar at top-left
    overlay = annotated.copy()
    cv2.rectangle(overlay, (10, 10), (355, 86), (18, 22, 31), -1)
    cv2.addWeighted(overlay, 0.72, annotated, 0.28, 0, annotated)

    display_total = counter.total_count if counter.total_count > 0 else sum(fallback_counts.values())
    d_color = DENSITY_COLORS.get(density.density_level, (200, 200, 200))
    cv2.putText(
        annotated,
        f"Counted: {counter.total_count}  (Unique Seen: {sum(fallback_counts.values())})",
        (20, 34),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.52,
        (240, 244, 248),
        1,
        cv2.LINE_AA,
    )
    cv2.putText(
        annotated,
        f"In: {counter.inbound_count}  Out: {counter.outbound_count}  Active: {density.active_vehicles}",
        (20, 56),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.46,
        (190, 200, 215),
        1,
        cv2.LINE_AA,
    )
    cv2.putText(
        annotated,
        f"Density: {density.density_level.upper()} ({density.density_score:.0f}/100)",
        (20, 77),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.48,
        d_color,
        1,
        cv2.LINE_AA,
    )
    return annotated


class TrafficVideoProcessor:
    """Processes an uploaded traffic video in CPU-friendly chunks."""

    def __init__(
        self,
        detector: BaseDetector,
        config: Optional[PipelineConfig] = None,
    ) -> None:
        self.detector = detector
        self.config = config or PipelineConfig()

    def process(
        self,
        input_video_path: str | Path,
        output_base_path: str | Path,
        progress_callback: Optional[Callable[[int, int, int], None]] = None,
        cancel_callback: Optional[Callable[[], bool]] = None,
    ) -> PipelineResult:
        start_wall = time.perf_counter()
        cap = cv2.VideoCapture(str(input_video_path))
        if not cap.isOpened():
            raise ValueError(f"Unable to open video file: {input_video_path}")

        src_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        if src_fps <= 1.0 or src_fps > 120.0:
            src_fps = 25.0
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 640)
        src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 480)

        # Downscale oversized frames once before inference & writing to save RAM/CPU
        if src_w > self.config.max_output_width:
            scale = self.config.max_output_width / float(src_w)
            proc_w = self.config.max_output_width
            proc_h = max(2, int(round(src_h * scale)) // 2 * 2)
        else:
            proc_w = src_w - (src_w % 2)
            proc_h = src_h - (src_h % 2)

        frame_skip = max(1, int(self.config.frame_skip))
        out_fps = max(5.0, src_fps / float(frame_skip))
        writer, actual_output_path = _open_browser_video_writer(
            Path(output_base_path), out_fps, proc_w, proc_h
        )

        tracker = IoUVehicleTracker(
            iou_threshold=0.25,
            max_age=max(4, int(round(src_fps / frame_skip))),
        )
        counter = LineCrossingCounter(
            frame_width=proc_w,
            frame_height=proc_h,
            line_y_ratio=self.config.line_y_ratio,
            direction_mode=self.config.direction_mode,
            min_hits=1 if frame_skip >= 3 else 2,
        )
        density_est = TrafficDensityEstimator(
            frame_width=proc_w,
            frame_height=proc_h,
            low_max_vehicles=self.config.low_max_vehicles,
            medium_max_vehicles=self.config.medium_max_vehicles,
            medium_occupancy_threshold=self.config.medium_occupancy_threshold,
            high_occupancy_threshold=self.config.high_occupancy_threshold,
        )

        sampled_records: List[SampledTrafficRecord] = []
        high_density_timestamps: List[Tuple[float, int, float]] = []
        density_scores: List[float] = []
        last_sample_time = -1.0
        last_high_alert_time = -10.0
        in_high_streak = False
        high_density_events = 0

        frame_idx = 0
        processed_frames = 0
        cancelled = False

        try:
            while True:
                if cancel_callback and frame_idx % 10 == 0 and cancel_callback():
                    cancelled = True
                    break

                ret, frame = cap.read()
                if not ret:
                    break

                if frame_idx % frame_skip != 0:
                    frame_idx += 1
                    continue

                if frame.shape[1] != proc_w or frame.shape[0] != proc_h:
                    frame = cv2.resize(
                        frame, (proc_w, proc_h), interpolation=cv2.INTER_AREA
                    )

                timestamp_sec = frame_idx / src_fps
                detections = self.detector.detect(
                    frame,
                    conf_threshold=self.config.conf_threshold,
                    nms_threshold=self.config.nms_threshold,
                )
                visible_tracks = tracker.update(detections, frame_idx, timestamp_sec)
                counter.update(visible_tracks, frame_idx, timestamp_sec)
                density = density_est.estimate(visible_tracks)
                density_scores.append(density.density_score)

                if density.density_level == "high":
                    if not in_high_streak:
                        high_density_events += 1
                        in_high_streak = True
                    if timestamp_sec - last_high_alert_time >= 5.0:
                        high_density_timestamps.append(
                            (timestamp_sec, density.active_vehicles, density.density_score)
                        )
                        last_high_alert_time = timestamp_sec
                else:
                    in_high_streak = False

                # Sample ~1 TrafficRecord per second of video
                if timestamp_sec - last_sample_time >= 1.0 or processed_frames == 0:
                    active_cats = {cat: 0 for cat in VEHICLE_CATEGORIES}
                    for tr in visible_tracks:
                        if tr.category in active_cats:
                            active_cats[tr.category] += 1
                    sampled_records.append(
                        SampledTrafficRecord(
                            frame_number=frame_idx,
                            timestamp_offset_seconds=round(timestamp_sec, 2),
                            active_vehicles_count=density.active_vehicles,
                            occupancy_ratio=density.occupancy_ratio,
                            density_score=density.density_score,
                            density_level=density.density_level,
                            car_count=active_cats["car"],
                            motorcycle_count=active_cats["motorcycle"],
                            bus_count=active_cats["bus"],
                            truck_count=active_cats["truck"],
                            bicycle_count=active_cats["bicycle"],
                        )
                    )
                    last_sample_time = timestamp_sec

                # Unique track counts (used for HUD if no line crossings happened yet)
                unique_cat_counts = {cat: 0 for cat in VEHICLE_CATEGORIES}
                for tr in tracker.get_all_tracks():
                    if tr.hits >= 2 and tr.category in unique_cat_counts:
                        unique_cat_counts[tr.category] += 1

                annotated = _draw_annotations(
                    frame, visible_tracks, counter, density, unique_cat_counts
                )
                writer.write(annotated)
                processed_frames += 1

                if progress_callback and (
                    processed_frames % 10 == 0 or (total_frames > 0 and frame_idx + frame_skip >= total_frames)
                ):
                    denom = max(1, total_frames if total_frames > 0 else frame_idx + 1)
                    pct = min(99, int((frame_idx / denom) * 100))
                    progress_callback(pct, frame_idx, denom)

                frame_idx += 1
        finally:
            cap.release()
            writer.release()

        analysis_duration = max(0.01, time.perf_counter() - start_wall)
        all_tracks = [t for t in tracker.get_all_tracks() if t.hits >= (1 if frame_skip >= 3 else 2)]

        # If line crossings occurred, report line-crossing counts; otherwise unique tracked vehicles
        if counter.total_count > 0:
            final_counts = dict(counter.category_counts)
            final_total = counter.total_count
        else:
            final_counts = {cat: 0 for cat in VEHICLE_CATEGORIES}
            for tr in all_tracks:
                if tr.category in final_counts:
                    final_counts[tr.category] += 1
            final_total = sum(final_counts.values())

        avg_density = round(float(np.mean(density_scores)), 1) if density_scores else 0.0
        peak_density = round(float(np.max(density_scores)), 1) if density_scores else 0.0

        if avg_density >= 65.0:
            overall_level = "high"
        elif avg_density >= 35.0:
            overall_level = "medium"
        else:
            overall_level = "low"

        video_duration = round(frame_idx / src_fps, 2) if frame_idx > 0 else 0.0
        proc_fps = round(processed_frames / analysis_duration, 2)

        return PipelineResult(
            cancelled=cancelled,
            total_frames=frame_idx,
            processed_frames=processed_frames,
            video_fps=round(src_fps, 2),
            video_duration_seconds=video_duration,
            analysis_duration_seconds=round(analysis_duration, 2),
            processing_fps=proc_fps,
            output_video_path=str(actual_output_path),
            total_vehicles=final_total,
            category_counts=final_counts,
            inbound_count=counter.inbound_count,
            outbound_count=counter.outbound_count,
            average_density_score=avg_density,
            peak_density_score=peak_density,
            overall_density_level=overall_level,
            high_density_events=high_density_events,
            sampled_records=sampled_records,
            tracks=all_tracks,
            high_density_timestamps=high_density_timestamps,
        )
