"""Unit tests for the modular AI detection, tracking, counting, and density engine."""

from pathlib import Path
import cv2
from django.conf import settings
from django.test import SimpleTestCase

from detection.services.base import Detection
from detection.services.counter import LineCrossingCounter
from detection.services.density import TrafficDensityEstimator
from detection.services.tracker import IoUVehicleTracker
from detection.services.yolox_detector import YOLOXOnnxDetector


class TrackerAndCounterTests(SimpleTestCase):
    def test_tracker_preserves_id_and_counter_prevents_duplicates(self):
        tracker = IoUVehicleTracker(iou_threshold=0.25, max_age=5)
        counter = LineCrossingCounter(
            frame_width=640, frame_height=480, line_y_ratio=0.5, direction_mode="both", min_hits=2
        )

        # Car moves top -> bottom across y=240 line without duplicate counting
        y_positions = [160, 200, 250, 290, 330]
        for idx, y in enumerate(y_positions):
            det = Detection(bbox=(100, y, 180, y + 60), category="car", class_id=2, confidence=0.88)
            tracks = tracker.update([det], frame_idx=idx, timestamp_sec=idx * 0.1)
            counter.update(tracks, frame_idx=idx, timestamp_sec=idx * 0.1)

        all_tracks = tracker.get_all_tracks()
        self.assertEqual(len(all_tracks), 1)
        self.assertEqual(all_tracks[0].track_id, 1)
        self.assertEqual(counter.total_count, 1)
        self.assertEqual(counter.inbound_count, 1)
        self.assertEqual(counter.outbound_count, 0)
        self.assertEqual(counter.category_counts["car"], 1)

    def test_density_estimator_levels(self):
        est = TrafficDensityEstimator(
            frame_width=640,
            frame_height=480,
            low_max_vehicles=2,
            medium_max_vehicles=5,
            medium_occupancy_threshold=0.12,
            high_occupancy_threshold=0.25,
        )
        tracker = IoUVehicleTracker()
        small_det = Detection(bbox=(10, 10, 50, 50), category="car", class_id=2, confidence=0.9)
        low_tracks = tracker.update([small_det], 0, 0.0)
        self.assertEqual(est.estimate(low_tracks).density_level, "low")

        # 6 vehicles -> high density
        many = [
            Detection(bbox=(i * 90, 100, i * 90 + 70, 180), category="car", class_id=2, confidence=0.9)
            for i in range(6)
        ]
        tracker_high = IoUVehicleTracker()
        high_tracks = tracker_high.update(many, 0, 0.0)
        self.assertEqual(est.estimate(high_tracks).density_level, "high")


class YOLOXDetectorSmokeTests(SimpleTestCase):
    def test_yolox_tiny_detects_vehicles_in_sample_video(self):
        model_path = Path(settings.MODELS_DIR) / "yolox_tiny.onnx"
        sample_video = Path(settings.BASE_DIR) / "sample_data" / "road_traffic_sample.mp4"
        self.assertTrue(model_path.exists(), f"Missing {model_path}")
        self.assertTrue(sample_video.exists(), f"Missing {sample_video}")

        det = YOLOXOnnxDetector(model_path=model_path, model_variant="yolox_tiny")
        cap = cv2.VideoCapture(str(sample_video))
        found = []
        for _ in range(25):
            ok, frame = cap.read()
            if not ok:
                break
            found.extend(det.detect(frame, conf_threshold=0.35))
        cap.release()
        det.close()

        self.assertGreater(len(found), 0)
        self.assertTrue(all(d.category in {"car", "motorcycle", "bus", "truck", "bicycle"} for d in found))

    def test_yolox_nano_loads_and_runs_inference(self):
        model_path = Path(settings.MODELS_DIR) / "yolox_nano.onnx"
        sample_video = Path(settings.BASE_DIR) / "sample_data" / "road_traffic_sample.mp4"
        self.assertTrue(model_path.exists(), f"Missing {model_path}")

        det = YOLOXOnnxDetector(model_path=model_path, model_variant="yolox_nano")
        cap = cv2.VideoCapture(str(sample_video))
        ok, frame = cap.read()
        cap.release()
        self.assertTrue(ok)
        detections = det.detect(frame, conf_threshold=0.25)
        det.close()
        self.assertIsInstance(detections, list)
