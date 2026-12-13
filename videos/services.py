"""Reusable video validation, metadata extraction, and job orchestration services."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, Tuple

import cv2
from django.conf import settings
from django.utils import timezone

from detection.services.worker_runner import ensure_worker_running

from .models import ProcessingJob, VideoUpload


def validate_uploaded_video(uploaded_file) -> Tuple[bool, str]:
    """Validate file extension, size limit, and non-empty upload."""
    if not uploaded_file:
        return False, "No video file was provided."

    ext = Path(uploaded_file.name).suffix.lower()
    if ext not in settings.ALLOWED_VIDEO_EXTENSIONS:
        return (
            False,
            f"Unsupported format '{ext}'. Allowed formats: MP4, AVI, MOV.",
        )

    max_bytes = settings.MAX_UPLOAD_SIZE_BYTES
    if uploaded_file.size <= 0:
        return False, "Uploaded file is empty."
    if uploaded_file.size > max_bytes:
        return (
            False,
            f"File exceeds maximum allowed size of {settings.MAX_UPLOAD_SIZE_MB} MB.",
        )
    return True, ""


def extract_video_metadata(video_path: str | Path) -> Dict[str, float | int | bool]:
    """Probe uploaded video using OpenCV to ensure readability and extract metadata."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        cap.release()
        return {"valid": False}

    fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
    if fps <= 0.5 or fps > 120.0:
        fps = 25.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    ok, _ = cap.read()
    cap.release()

    if not ok or width <= 0 or height <= 0:
        return {"valid": False}

    duration = round(total_frames / fps, 2) if total_frames > 0 else 0.0
    return {
        "valid": True,
        "fps": round(fps, 2),
        "total_frames": total_frames,
        "width": width,
        "height": height,
        "duration_seconds": duration,
    }


def enqueue_video_analysis(
    video: VideoUpload,
    user,
    line_y_ratio: float = 0.60,
    direction_mode: str = "both",
) -> Tuple[ProcessingJob, bool]:
    """Queue a new ProcessingJob unless one is already active for this video."""
    existing = video.jobs.filter(status__in=["queued", "processing"]).first()
    if existing:
        ensure_worker_running()
        return existing, False

    clamped_ratio = max(0.15, min(0.85, float(line_y_ratio)))
    if direction_mode not in ("both", "inbound", "outbound"):
        direction_mode = "both"

    video.counting_line_y_ratio = clamped_ratio
    video.counting_line_direction = direction_mode
    video.save(update_fields=["counting_line_y_ratio", "counting_line_direction"])

    job = ProcessingJob.objects.create(
        video=video,
        user=user,
        status="queued",
        progress_percent=0,
        total_frames_to_process=video.total_frames,
    )
    ensure_worker_running()
    return job, True


def request_job_cancellation(job: ProcessingJob) -> str:
    """Cancel a queued job immediately or signal a processing job to stop."""
    if job.status == "queued":
        job.cancel_requested = True
        job.status = "cancelled"
        job.completed_at = timezone.now()
        job.save(update_fields=["cancel_requested", "status", "completed_at"])
        return "cancelled"
    if job.status == "processing":
        job.cancel_requested = True
        job.save(update_fields=["cancel_requested"])
        return "cancelling"
    return job.status


def delete_video_and_files(video: VideoUpload) -> None:
    """Safely remove stored video files from media disk and delete DB record."""
    for field in (video.video_file, video.processed_file):
        if field and field.name:
            try:
                path = Path(field.path)
                if path.exists() and path.is_file():
                    os.remove(path)
            except (OSError, ValueError):
                pass
    video.delete()
