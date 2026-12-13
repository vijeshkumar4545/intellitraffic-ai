"""Traffic density estimation using vehicle count and road-occupancy proxy."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List

import numpy as np

from .tracker import VehicleTrack


@dataclass(slots=True)
class DensitySnapshot:
    """Estimated density metrics for a sampled frame."""

    active_vehicles: int
    occupancy_ratio: float  # 0.0 to 1.0 visual road-occupancy proxy
    density_score: float    # 0.0 to 100.0 normalized index
    density_level: str      # 'low', 'medium', 'high'


class TrafficDensityEstimator:
    """Configurable visual traffic density estimator (Low / Medium / High).

    Note: This is an estimated visual proxy derived from vehicle counts and
    2D bounding-box frame occupancy, not an exact physical road capacity metric.
    """

    def __init__(
        self,
        frame_width: int,
        frame_height: int,
        low_max_vehicles: int = 5,
        medium_max_vehicles: int = 12,
        medium_occupancy_threshold: float = 0.12,
        high_occupancy_threshold: float = 0.25,
    ) -> None:
        self.frame_width = max(1, frame_width)
        self.frame_height = max(1, frame_height)
        self.low_max_vehicles = max(1, low_max_vehicles)
        self.medium_max_vehicles = max(self.low_max_vehicles + 1, medium_max_vehicles)
        self.medium_occupancy_threshold = medium_occupancy_threshold
        self.high_occupancy_threshold = max(
            medium_occupancy_threshold + 0.01, high_occupancy_threshold
        )
        # Tiny 64x36 grid avoids double-counting overlapping bounding boxes at <0.05ms cost
        self._grid_w = 64
        self._grid_h = 36

    def estimate(self, tracks: List[VehicleTrack]) -> DensitySnapshot:
        active_count = len(tracks)
        if active_count == 0:
            return DensitySnapshot(
                active_vehicles=0,
                occupancy_ratio=0.0,
                density_score=0.0,
                density_level="low",
            )

        mask = np.zeros((self._grid_h, self._grid_w), dtype=np.uint8)
        sx = self._grid_w / float(self.frame_width)
        sy = self._grid_h / float(self.frame_height)

        for track in tracks:
            x1, y1, x2, y2 = track.bbox
            gx1 = max(0, min(self._grid_w - 1, int(x1 * sx)))
            gy1 = max(0, min(self._grid_h - 1, int(y1 * sy)))
            gx2 = max(gx1 + 1, min(self._grid_w, int(np.ceil(x2 * sx))))
            gy2 = max(gy1 + 1, min(self._grid_h, int(np.ceil(y2 * sy))))
            mask[gy1:gy2, gx1:gx2] = 1

        occupancy = float(mask.mean())

        if (
            active_count > self.medium_max_vehicles
            or occupancy >= self.high_occupancy_threshold
        ):
            level = "high"
        elif (
            active_count > self.low_max_vehicles
            or occupancy >= self.medium_occupancy_threshold
        ):
            level = "medium"
        else:
            level = "low"

        # Smooth 0-100 index combining normalized count & occupancy
        count_norm = min(1.0, active_count / float(self.medium_max_vehicles * 1.4))
        occ_norm = min(1.0, occupancy / float(self.high_occupancy_threshold * 1.3))
        score = round((0.6 * count_norm + 0.4 * occ_norm) * 100.0, 1)

        return DensitySnapshot(
            active_vehicles=active_count,
            occupancy_ratio=round(occupancy, 4),
            density_score=score,
            density_level=level,
        )
