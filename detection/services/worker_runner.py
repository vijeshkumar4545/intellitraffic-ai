"""Single-instance background worker process for AI video processing."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path
from typing import Optional

from django.conf import settings
from django.db import close_old_connections, transaction
from django.utils import timezone

from accounts.models import SystemSettings
from alerts.models import Alert
from detection.models import TrafficRecord, VehicleDetection
from detection.services import PipelineConfig, TrafficVideoProcessor, detector_manager
from videos.models import AnalysisResult, ProcessingJob

logger = logging.getLogger(__name__)

LOCK_FILE = Path(settings.BASE_DIR) / ".worker_heartbeat.json"


def is_worker_alive(max_age_sec: float = 8.0) -> bool:
    """Check whether a background worker updated its heartbeat recently."""
    if not LOCK_FILE.exists():
        return False
    try:
        data = json.loads(LOCK_FILE.read_text(encoding="utf-8"))
        ts = float(data.get("heartbeat", 0.0))
        return (time.time() - ts) < max_age_sec
    except (OSError, ValueError, json.JSONDecodeError):
        return False


def _write_heartbeat(pid: int) -> None:
    tmp_path = LOCK_FILE.with_suffix(".tmp")
    payload = json.dumps({"pid": pid, "heartbeat": time.time()})
    tmp_path.write_text(payload, encoding="utf-8")
    os.replace(tmp_path, LOCK_FILE)


def _clear_heartbeat() -> None:
    try:
        if LOCK_FILE.exists():
            LOCK_FILE.unlink()
    except OSError:
        pass


def ensure_worker_running() -> bool:
    """Spawn a detached singleton worker subprocess if none is currently alive."""
    if not getattr(settings, "AUTO_START_WORKER", True):
        return is_worker_alive()
    if is_worker_alive():
        return True

    manage_py = str(Path(settings.BASE_DIR) / "manage.py")
    cmd = [sys.executable, manage_py, "run_worker", "--idle-exit", "180"]
    creation_flags = 0
    if sys.platform == "win32":
        creation_flags = (
            getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        )

    subprocess.Popen(
        cmd,
        cwd=str(settings.BASE_DIR),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
        creationflags=creation_flags,
        close_fds=(sys.platform != "win32"),
    )
    return True


def _resolve_model_path(model_variant: str) -> Path:
    filename = "yolox_nano.onnx" if model_variant == "yolox_nano" else "yolox_tiny.onnx"
    return Path(settings.MODELS_DIR) / filename


def process_single_job(job_id: int) -> None:
    """Execute AI detection, tracking, counting, and persistence for one ProcessingJob."""
    close_old_connections()
    pid = os.getpid()

    with transaction.atomic():
        job = (
            ProcessingJob.objects.select_for_update()
            .select_related("video", "user")
            .filter(pk=job_id, status="queued")
            .first()
        )
        if not job:
            return
        if job.cancel_requested:
            job.status = "cancelled"
            job.completed_at = timezone.now()
            job.save(update_fields=["status", "completed_at"])
            return
        job.status = "processing"
        job.started_at = timezone.now()
        job.worker_pid = pid
        job.progress_percent = 1
        job.save(
            update_fields=["status", "started_at", "worker_pid", "progress_percent"]
        )

    video = job.video
    sys_cfg = SystemSettings.get_active()
    model_path = _resolve_model_path(sys_cfg.model_variant)

    try:
        detector = detector_manager.get_detector(
            model_path=model_path, model_variant=sys_cfg.model_variant
        )
        pipeline_cfg = PipelineConfig(
            conf_threshold=sys_cfg.confidence_threshold,
            nms_threshold=sys_cfg.nms_threshold,
            frame_skip=sys_cfg.frame_skip,
            max_output_width=sys_cfg.max_output_width,
            line_y_ratio=video.counting_line_y_ratio,
            direction_mode=video.counting_line_direction,
            low_max_vehicles=sys_cfg.low_max_vehicles,
            medium_max_vehicles=sys_cfg.medium_max_vehicles,
            medium_occupancy_threshold=sys_cfg.medium_occupancy_threshold,
            high_occupancy_threshold=sys_cfg.high_occupancy_threshold,
        )
        processor = TrafficVideoProcessor(detector=detector, config=pipeline_cfg)

        input_path = Path(video.video_file.path)
        rel_out_dir = Path("processed") / timezone.now().strftime("%Y/%m")
        abs_out_dir = Path(settings.MEDIA_ROOT) / rel_out_dir
        abs_out_dir.mkdir(parents=True, exist_ok=True)
        out_base = abs_out_dir / f"processed_job_{job.pk}"

        last_hb = time.time()

        def _on_progress(pct: int, current_frame: int, total_frames: int) -> None:
            nonlocal last_hb
            now = time.time()
            if now - last_hb >= 1.5:
                _write_heartbeat(pid)
                last_hb = now
            ProcessingJob.objects.filter(pk=job.pk).update(
                progress_percent=pct,
                current_frame=current_frame,
                total_frames_to_process=total_frames,
            )

        def _is_cancelled() -> bool:
            return ProcessingJob.objects.filter(
                pk=job.pk, cancel_requested=True
            ).exists()

        result = processor.process(
            input_video_path=input_path,
            output_base_path=out_base,
            progress_callback=_on_progress,
            cancel_callback=_is_cancelled,
        )

        if result.cancelled:
            out_file = Path(result.output_video_path)
            if out_file.exists():
                out_file.unlink()
            ProcessingJob.objects.filter(pk=job.pk).update(
                status="cancelled",
                completed_at=timezone.now(),
            )
            return

        rel_output = Path(result.output_video_path).relative_to(settings.MEDIA_ROOT)
        now_dt = timezone.now()

        with transaction.atomic():
            video.processed_file.name = rel_output.as_posix()
            video.duration_seconds = result.video_duration_seconds
            video.fps = result.video_fps
            video.total_frames = result.total_frames
            video.save(
                update_fields=[
                    "processed_file",
                    "duration_seconds",
                    "fps",
                    "total_frames",
                ]
            )

            analysis = AnalysisResult.objects.create(
                video=video,
                job=job,
                user=job.user,
                total_vehicles=result.total_vehicles,
                car_count=result.category_counts.get("car", 0),
                motorcycle_count=result.category_counts.get("motorcycle", 0),
                bus_count=result.category_counts.get("bus", 0),
                truck_count=result.category_counts.get("truck", 0),
                bicycle_count=result.category_counts.get("bicycle", 0),
                inbound_count=result.inbound_count,
                outbound_count=result.outbound_count,
                average_density_score=result.average_density_score,
                peak_density_score=result.peak_density_score,
                density_level=result.overall_density_level,
                high_density_events=result.high_density_events,
                analysis_duration_seconds=result.analysis_duration_seconds,
                processing_fps=result.processing_fps,
                model_used=sys_cfg.model_variant,
                confidence_threshold=sys_cfg.confidence_threshold,
                frame_skip=sys_cfg.frame_skip,
            )

            traffic_rows = [
                TrafficRecord(
                    analysis=analysis,
                    recorded_at=now_dt
                    + timedelta(seconds=rec.timestamp_offset_seconds),
                    timestamp_offset_seconds=rec.timestamp_offset_seconds,
                    frame_number=rec.frame_number,
                    active_vehicles_count=rec.active_vehicles_count,
                    occupancy_ratio=rec.occupancy_ratio,
                    density_score=rec.density_score,
                    density_level=rec.density_level,
                    car_count=rec.car_count,
                    motorcycle_count=rec.motorcycle_count,
                    bus_count=rec.bus_count,
                    truck_count=rec.truck_count,
                    bicycle_count=rec.bicycle_count,
                )
                for rec in result.sampled_records
            ]
            if traffic_rows:
                TrafficRecord.objects.bulk_create(traffic_rows, batch_size=250)

            detection_rows = [
                VehicleDetection(
                    analysis=analysis,
                    track_id=tr.track_id,
                    category=tr.category,
                    confidence=round(tr.peak_confidence, 4),
                    first_seen_frame=tr.first_seen_frame,
                    last_seen_frame=tr.last_seen_frame,
                    crossed_line=tr.counted,
                    direction=tr.direction,
                    timestamp_offset_seconds=round(
                        tr.crossed_time if tr.crossed_time is not None else tr.first_seen_time,
                        2,
                    ),
                )
                for tr in result.tracks
            ]
            if detection_rows:
                VehicleDetection.objects.bulk_create(detection_rows, batch_size=250)

            _generate_alerts_for_analysis(analysis, result)

            ProcessingJob.objects.filter(pk=job.pk).update(
                status="completed",
                progress_percent=100,
                current_frame=result.total_frames,
                total_frames_to_process=result.total_frames,
                completed_at=now_dt,
            )

    except Exception as exc:
        logger.exception("ProcessingJob #%s failed: %s", job.pk, exc)
        ProcessingJob.objects.filter(pk=job.pk).update(
            status="failed",
            error_message=str(exc)[:1000],
            completed_at=timezone.now(),
        )
    finally:
        close_old_connections()


def _generate_alerts_for_analysis(analysis: AnalysisResult, result) -> None:
    """Create real traffic alerts derived from measured analysis outputs."""
    alerts_to_create = []
    if result.high_density_timestamps:
        first_ts, max_active, _ = max(
            result.high_density_timestamps, key=lambda item: item[2]
        )
        severity = (
            "critical"
            if result.peak_density_score >= 80.0 or result.high_density_events >= 3
            else "warning"
        )
        alerts_to_create.append(
            Alert(
                user=analysis.user,
                video=analysis.video,
                analysis=analysis,
                alert_type="high_density",
                severity=severity,
                title=f"High Traffic Density Detected in {analysis.video.title}",
                message=(
                    f"Observed {result.high_density_events} high-density episode(s) "
                    f"with peak density score {result.peak_density_score:.1f}/100 "
                    f"and up to {max_active} simultaneous vehicles at t={first_ts:.1f}s."
                ),
                density_level="high",
                vehicle_count=max_active,
                timestamp_offset_seconds=round(first_ts, 2),
            )
        )
    elif result.overall_density_level == "medium" and result.peak_density_score >= 55.0:
        alerts_to_create.append(
            Alert(
                user=analysis.user,
                video=analysis.video,
                analysis=analysis,
                alert_type="congestion_watch",
                severity="info",
                title=f"Moderate Congestion Spike in {analysis.video.title}",
                message=(
                    f"Average density {result.average_density_score:.1f}/100 "
                    f"(peak {result.peak_density_score:.1f}/100) across {result.total_vehicles} vehicles."
                ),
                density_level="medium",
                vehicle_count=result.total_vehicles,
                timestamp_offset_seconds=0.0,
            )
        )

    heavy_count = analysis.bus_count + analysis.truck_count
    if analysis.total_vehicles >= 5 and (heavy_count / analysis.total_vehicles) >= 0.30:
        alerts_to_create.append(
            Alert(
                user=analysis.user,
                video=analysis.video,
                analysis=analysis,
                alert_type="heavy_vehicle_surge",
                severity="warning",
                title=f"Elevated Heavy Vehicle Share in {analysis.video.title}",
                message=(
                    f"Buses and trucks accounted for {heavy_count} of {analysis.total_vehicles} "
                    f"vehicles ({(heavy_count / analysis.total_vehicles) * 100:.0f}%)."
                ),
                density_level=analysis.density_level,
                vehicle_count=heavy_count,
                timestamp_offset_seconds=0.0,
            )
        )

    if alerts_to_create:
        Alert.objects.bulk_create(alerts_to_create)


def run_worker_loop(
    once: bool = False,
    poll_interval: float = 1.5,
    idle_exit_seconds: Optional[int] = None,
) -> None:
    """Poll SQLite queue and process one video job at a time."""
    pid = os.getpid()
    idle_start: Optional[float] = None
    _write_heartbeat(pid)
    logger.info("IntelliTraffic AI Worker started (pid=%d).", pid)

    try:
        while True:
            _write_heartbeat(pid)
            close_old_connections()

            # Reset any orphaned 'processing' jobs from an unexpected prior crash
            stale_cutoff = timezone.now() - timedelta(minutes=30)
            ProcessingJob.objects.filter(
                status="processing", started_at__lt=stale_cutoff
            ).update(
                status="failed",
                error_message="Job timed out or worker terminated unexpectedly.",
                completed_at=timezone.now(),
            )

            next_job = (
                ProcessingJob.objects.filter(status="queued")
                .order_by("created_at")
                .first()
            )
            if next_job:
                idle_start = None
                process_single_job(next_job.pk)
                if once:
                    break
            else:
                if once:
                    break
                if idle_exit_seconds is not None:
                    if idle_start is None:
                        idle_start = time.time()
                    elif (time.time() - idle_start) >= idle_exit_seconds:
                        logger.info("Worker idle timeout reached; exiting cleanly.")
                        break
                time.sleep(poll_interval)
    except KeyboardInterrupt:
        logger.info("Worker interrupted; shutting down.")
    finally:
        detector_manager.release()
        _clear_heartbeat()
