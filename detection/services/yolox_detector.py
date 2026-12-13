"""Megvii YOLOX ONNX Runtime CPU detector implementation (Apache-2.0)."""

from __future__ import annotations

import logging
import os
import threading
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np
import onnxruntime as ort

from .base import BaseDetector, Detection

logger = logging.getLogger(__name__)

# COCO 80-class indices restricted to traffic-relevant vehicle classes
COCO_VEHICLE_CLASS_MAP: Dict[int, str] = {
    1: "bicycle",
    2: "car",
    3: "motorcycle",
    5: "bus",
    7: "truck",
}

VEHICLE_CLASS_IDS = tuple(COCO_VEHICLE_CLASS_MAP.keys())


def _preprocess_yolox(
    img_bgr: np.ndarray, input_size: Tuple[int, int]
) -> Tuple[np.ndarray, float]:
    """Letterbox and format BGR image to NCHW float32 matching Megvii YOLOX preproc."""
    in_h, in_w = input_size
    padded_img = np.ones((in_h, in_w, 3), dtype=np.uint8) * 114

    ratio = min(in_h / img_bgr.shape[0], in_w / img_bgr.shape[1])
    resized_w = max(1, int(img_bgr.shape[1] * ratio))
    resized_h = max(1, int(img_bgr.shape[0] * ratio))

    resized_img = cv2.resize(
        img_bgr,
        (resized_w, resized_h),
        interpolation=cv2.INTER_LINEAR,
    ).astype(np.uint8)
    padded_img[:resized_h, :resized_w] = resized_img

    # NCHW float32 in [0, 255] BGR order as expected by Megvii official ONNX exports
    chw = padded_img.transpose((2, 0, 1))
    return np.ascontiguousarray(chw, dtype=np.float32)[None, :, :, :], ratio


def _nms_single_class(
    boxes: np.ndarray, scores: np.ndarray, nms_thr: float
) -> List[int]:
    """Fast NumPy single-class Non-Maximum Suppression."""
    x1 = boxes[:, 0]
    y1 = boxes[:, 1]
    x2 = boxes[:, 2]
    y2 = boxes[:, 3]
    areas = (x2 - x1 + 1.0) * (y2 - y1 + 1.0)
    order = scores.argsort()[::-1]

    keep: List[int] = []
    while order.size > 0:
        i = int(order[0])
        keep.append(i)
        if order.size == 1:
            break
        xx1 = np.maximum(x1[i], x1[order[1:]])
        yy1 = np.maximum(y1[i], y1[order[1:]])
        xx2 = np.minimum(x2[i], x2[order[1:]])
        yy2 = np.minimum(y2[i], y2[order[1:]])

        w = np.maximum(0.0, xx2 - xx1 + 1.0)
        h = np.maximum(0.0, yy2 - yy1 + 1.0)
        inter = w * h
        ovr = inter / np.maximum(areas[i] + areas[order[1:]] - inter, 1e-6)
        inds = np.where(ovr <= nms_thr)[0]
        order = order[inds + 1]
    return keep


class YOLOXOnnxDetector(BaseDetector):
    """CPU-optimized Megvii YOLOX detector powered by ONNX Runtime."""

    def __init__(
        self,
        model_path: str | Path,
        model_variant: str = "yolox_tiny",
        input_size: Tuple[int, int] = (416, 416),
        num_threads: Optional[int] = None,
    ) -> None:
        self.model_path = Path(model_path)
        self._model_variant = model_variant
        if not self.model_path.exists():
            raise FileNotFoundError(
                f"YOLOX ONNX weights not found at {self.model_path}. "
                "Download official Megvii YOLOX weights before running inference."
            )

        sess_options = ort.SessionOptions()
        sess_options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        if num_threads is None:
            cpu_count = os.cpu_count() or 4
            # Leave headroom on 8-core / 12-thread CPUs for web UI responsiveness
            num_threads = max(2, min(4, cpu_count // 2))
        sess_options.intra_op_num_threads = num_threads
        sess_options.inter_op_num_threads = 1

        self.session = ort.InferenceSession(
            str(self.model_path),
            sess_options=sess_options,
            providers=["CPUExecutionProvider"],
        )

        model_input = self.session.get_inputs()[0]
        self.input_name = model_input.name
        shape = model_input.shape
        # Respect fixed ONNX input dimensions if the exported graph defines them statically
        if (
            len(shape) == 4
            and isinstance(shape[2], int)
            and isinstance(shape[3], int)
        ):
            self.input_size = (shape[2], shape[3])
        else:
            self.input_size = input_size

        self._grids, self._expanded_strides = self._build_grids(self.input_size)
        logger.info(
            "Loaded %s (%s) on CPUExecutionProvider with input_size=%s, threads=%d",
            self._model_variant,
            self.model_path.name,
            self.input_size,
            num_threads,
        )

    @property
    def model_name(self) -> str:
        return self._model_variant

    @staticmethod
    def _build_grids(
        input_size: Tuple[int, int],
    ) -> Tuple[np.ndarray, np.ndarray]:
        strides = (8, 16, 32)
        grids = []
        expanded_strides = []
        for stride in strides:
            hsize = input_size[0] // stride
            wsize = input_size[1] // stride
            xv, yv = np.meshgrid(np.arange(wsize), np.arange(hsize))
            grid = np.stack((xv, yv), 2).reshape(1, -1, 2)
            grids.append(grid)
            expanded_strides.append(np.full((*grid.shape[:2], 1), stride))
        return (
            np.concatenate(grids, axis=1).astype(np.float32),
            np.concatenate(expanded_strides, axis=1).astype(np.float32),
        )

    def _decode_outputs(self, raw_output: np.ndarray) -> np.ndarray:
        preds = raw_output.copy()
        preds[..., :2] = (preds[..., :2] + self._grids) * self._expanded_strides
        preds[..., 2:4] = np.exp(preds[..., 2:4]) * self._expanded_strides
        return preds[0]

    def detect(
        self,
        frame_bgr: np.ndarray,
        conf_threshold: float = 0.35,
        nms_threshold: float = 0.45,
    ) -> List[Detection]:
        if frame_bgr is None or frame_bgr.size == 0:
            return []

        img_h, img_w = frame_bgr.shape[:2]
        blob, ratio = _preprocess_yolox(frame_bgr, self.input_size)
        raw_outputs = self.session.run(None, {self.input_name: blob})
        predictions = self._decode_outputs(raw_outputs[0])

        # Objectness * vehicle class probabilities only (saves NMS & argmax work)
        obj_conf = predictions[:, 4:5]
        vehicle_probs = predictions[:, [5 + cid for cid in VEHICLE_CLASS_IDS]]
        vehicle_scores = obj_conf * vehicle_probs

        best_local_idx = vehicle_scores.argmax(axis=1)
        best_scores = vehicle_scores[np.arange(len(best_local_idx)), best_local_idx]

        mask = best_scores >= conf_threshold
        if not np.any(mask):
            return []

        boxes = predictions[mask, :4]
        filtered_scores = best_scores[mask]
        filtered_local_cls = best_local_idx[mask]

        xyxy = np.empty_like(boxes)
        half_w = boxes[:, 2] * 0.5
        half_h = boxes[:, 3] * 0.5
        xyxy[:, 0] = boxes[:, 0] - half_w
        xyxy[:, 1] = boxes[:, 1] - half_h
        xyxy[:, 2] = boxes[:, 0] + half_w
        xyxy[:, 3] = boxes[:, 1] + half_h
        xyxy /= ratio

        # Clip to frame boundaries
        xyxy[:, 0] = np.clip(xyxy[:, 0], 0.0, float(img_w))
        xyxy[:, 1] = np.clip(xyxy[:, 1], 0.0, float(img_h))
        xyxy[:, 2] = np.clip(xyxy[:, 2], 0.0, float(img_w))
        xyxy[:, 3] = np.clip(xyxy[:, 3], 0.0, float(img_h))

        keep = _nms_single_class(xyxy, filtered_scores, nms_threshold)
        detections: List[Detection] = []
        for idx in keep:
            x1, y1, x2, y2 = xyxy[idx]
            if (x2 - x1) < 4.0 or (y2 - y1) < 4.0:
                continue
            coco_cid = VEHICLE_CLASS_IDS[int(filtered_local_cls[idx])]
            detections.append(
                Detection(
                    bbox=(float(x1), float(y1), float(x2), float(y2)),
                    category=COCO_VEHICLE_CLASS_MAP[coco_cid],
                    class_id=coco_cid,
                    confidence=float(filtered_scores[idx]),
                )
            )
        return detections

    def close(self) -> None:
        self.session = None


class SingletonDetectorManager:
    """Ensures at most one ONNX model instance is resident in memory."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._detector: Optional[YOLOXOnnxDetector] = None
        self._active_key: Optional[Tuple[str, str]] = None

    def get_detector(
        self, model_path: str | Path, model_variant: str = "yolox_tiny"
    ) -> YOLOXOnnxDetector:
        resolved = str(Path(model_path).resolve())
        key = (resolved, model_variant)
        with self._lock:
            if self._detector is not None and self._active_key == key:
                return self._detector
            if self._detector is not None:
                self._detector.close()
                self._detector = None
            self._detector = YOLOXOnnxDetector(
                model_path=resolved,
                model_variant=model_variant,
            )
            self._active_key = key
            return self._detector

    def release(self) -> None:
        with self._lock:
            if self._detector is not None:
                self._detector.close()
                self._detector = None
                self._active_key = None


detector_manager = SingletonDetectorManager()
