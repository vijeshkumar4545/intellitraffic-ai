"""Base abstractions for modular vehicle object detectors."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import List, Tuple

import numpy as np


VEHICLE_CATEGORIES: Tuple[str, ...] = (
    "car",
    "motorcycle",
    "bus",
    "truck",
    "bicycle",
)


@dataclass(slots=True)
class Detection:
    """Single-frame vehicle detection result."""

    bbox: Tuple[float, float, float, float]  # (x1, y1, x2, y2) in frame pixels
    category: str
    class_id: int
    confidence: float


class BaseDetector(ABC):
    """Abstract base class so detection backends can be swapped cleanly."""

    @property
    @abstractmethod
    def model_name(self) -> str:
        """Human-readable identifier of the underlying detection model."""

    @abstractmethod
    def detect(
        self,
        frame_bgr: np.ndarray,
        conf_threshold: float = 0.35,
        nms_threshold: float = 0.45,
    ) -> List[Detection]:
        """Run object detection on a single BGR frame and return vehicle detections."""

    def close(self) -> None:
        """Release any held runtime resources."""
        return None
