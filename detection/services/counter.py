"""Virtual line-crossing counter with directional and duplicate-free logic."""

from __future__ import annotations

from typing import Dict, List, Tuple

from .base import VEHICLE_CATEGORIES
from .tracker import VehicleTrack


class LineCrossingCounter:
    """Counts unique tracked vehicles crossing a configurable virtual line."""

    def __init__(
        self,
        frame_width: int,
        frame_height: int,
        line_y_ratio: float = 0.60,
        direction_mode: str = "both",
        min_hits: int = 2,
    ) -> None:
        self.frame_width = frame_width
        self.frame_height = frame_height
        self.line_y_ratio = max(0.10, min(0.90, float(line_y_ratio)))
        self.line_y = int(round(self.frame_height * self.line_y_ratio))
        self.direction_mode = direction_mode  # 'both', 'inbound', 'outbound'
        self.min_hits = max(1, min_hits)

        self.total_count: int = 0
        self.inbound_count: int = 0
        self.outbound_count: int = 0
        self.category_counts: Dict[str, int] = {cat: 0 for cat in VEHICLE_CATEGORIES}

    @property
    def line_endpoints(self) -> Tuple[Tuple[int, int], Tuple[int, int]]:
        return ((0, self.line_y), (self.frame_width, self.line_y))

    def update(
        self,
        tracks: List[VehicleTrack],
        frame_idx: int,
        timestamp_sec: float,
    ) -> List[VehicleTrack]:
        """Check visible tracks for virtual line crossings and return newly counted ones."""
        newly_counted: List[VehicleTrack] = []
        for track in tracks:
            if track.counted or track.hits < self.min_hits:
                continue
            if track.previous_centroid is None:
                continue

            prev_y = track.previous_centroid[1]
            curr_y = track.current_centroid[1]

            # Crossing top -> bottom (approaching / inbound)
            crossed_inbound = prev_y < self.line_y <= curr_y
            # Crossing bottom -> top (receding / outbound)
            crossed_outbound = prev_y > self.line_y >= curr_y

            if not (crossed_inbound or crossed_outbound):
                continue

            direction = "inbound" if crossed_inbound else "outbound"
            if self.direction_mode != "both" and direction != self.direction_mode:
                continue

            track.counted = True
            track.direction = direction
            track.crossed_frame = frame_idx
            track.crossed_time = timestamp_sec

            self.total_count += 1
            if direction == "inbound":
                self.inbound_count += 1
            else:
                self.outbound_count += 1

            if track.category in self.category_counts:
                self.category_counts[track.category] += 1
            else:
                self.category_counts[track.category] = 1

            newly_counted.append(track)

        return newly_counted
