"""Modular vehicle detection, tracking, counting, and density services."""

from .base import BaseDetector, Detection, VEHICLE_CATEGORIES
from .counter import LineCrossingCounter
from .density import DensitySnapshot, TrafficDensityEstimator
from .pipeline import PipelineConfig, PipelineResult, TrafficVideoProcessor
from .tracker import IoUVehicleTracker, VehicleTrack
from .yolox_detector import YOLOXOnnxDetector, detector_manager

__all__ = [
    "BaseDetector",
    "Detection",
    "VEHICLE_CATEGORIES",
    "LineCrossingCounter",
    "DensitySnapshot",
    "TrafficDensityEstimator",
    "PipelineConfig",
    "PipelineResult",
    "TrafficVideoProcessor",
    "IoUVehicleTracker",
    "VehicleTrack",
    "YOLOXOnnxDetector",
    "detector_manager",
]
