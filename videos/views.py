"""Views and JSON endpoints for video upload, analysis control, and history."""

import mimetypes
import os
import re
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponse, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.models import SystemSettings

from .models import ProcessingJob, VideoUpload
from .services import (
    delete_video_and_files,
    enqueue_video_analysis,
    extract_video_metadata,
    request_job_cancellation,
    validate_uploaded_video,
)


def _serialize_video_status(video: VideoUpload) -> dict:
    job = video.latest_job
    analysis = video.latest_analysis
    return {
        "video_id": video.pk,
        "title": video.title,
        "original_filename": video.original_filename,
        "video_url": video.video_file.url if video.video_file else "",
        "processed_url": video.processed_file.url if video.processed_file else "",
        "duration_seconds": video.duration_seconds,
        "fps": video.fps,
        "width": video.width,
        "height": video.height,
        "counting_line_y_ratio": video.counting_line_y_ratio,
        "counting_line_direction": video.counting_line_direction,
        "job": {
            "id": job.pk,
            "status": job.status,
            "progress_percent": job.progress_percent,
            "current_frame": job.current_frame,
            "total_frames": job.total_frames_to_process,
            "cancel_requested": job.cancel_requested,
            "error_message": job.error_message,
        }
        if job
        else None,
        "analysis": {
            "id": analysis.pk,
            "total_vehicles": analysis.total_vehicles,
            "car_count": analysis.car_count,
            "motorcycle_count": analysis.motorcycle_count,
            "bus_count": analysis.bus_count,
            "truck_count": analysis.truck_count,
            "bicycle_count": analysis.bicycle_count,
            "inbound_count": analysis.inbound_count,
            "outbound_count": analysis.outbound_count,
            "average_density_score": analysis.average_density_score,
            "peak_density_score": analysis.peak_density_score,
            "density_level": analysis.density_level,
            "high_density_events": analysis.high_density_events,
            "analysis_duration_seconds": analysis.analysis_duration_seconds,
            "processing_fps": analysis.processing_fps,
            "model_used": analysis.model_used,
            "confidence_threshold": analysis.confidence_threshold,
            "frame_skip": analysis.frame_skip,
        }
        if analysis
        else None,
    }


@login_required
def video_analysis_view(request, video_id=None):
    user_videos = VideoUpload.objects.filter(user=request.user).order_by("-uploaded_at")
    selected_video = None

    if video_id is not None:
        selected_video = get_object_or_404(VideoUpload, pk=video_id, user=request.user)
    else:
        # Preserve active job view if user navigates away and returns
        active_job = (
            ProcessingJob.objects.filter(
                user=request.user, status__in=["processing", "queued"]
            )
            .select_related("video")
            .order_by("-created_at")
            .first()
        )
        if active_job:
            selected_video = active_job.video
        else:
            selected_video = user_videos.first()

    sys_cfg = SystemSettings.get_active()
    return render(
        request,
        "videos/analysis.html",
        {
            "selected_video": selected_video,
            "recent_videos": user_videos[:8],
            "initial_state": _serialize_video_status(selected_video)
            if selected_video
            else None,
            "max_upload_mb": settings.MAX_UPLOAD_SIZE_MB,
            "settings_obj": sys_cfg,
            "active_nav": "analysis",
        },
    )


@login_required
@require_POST
def upload_video_api(request):
    uploaded = request.FILES.get("video_file")
    ok, err = validate_uploaded_video(uploaded)
    if not ok:
        return JsonResponse({"ok": False, "error": err}, status=400)

    raw_title = (request.POST.get("title") or "").strip()
    title = raw_title[:200] if raw_title else Path(uploaded.name).stem[:200]

    try:
        line_y = float(request.POST.get("counting_line_y_ratio", 0.60))
    except (TypeError, ValueError):
        line_y = 0.60
    line_y = max(0.15, min(0.85, line_y))

    direction = request.POST.get("counting_line_direction", "both")
    if direction not in ("both", "inbound", "outbound"):
        direction = "both"

    video = VideoUpload.objects.create(
        user=request.user,
        title=title,
        original_filename=os.path.basename(uploaded.name)[:255],
        video_file=uploaded,
        file_size_bytes=uploaded.size,
        counting_line_y_ratio=line_y,
        counting_line_direction=direction,
    )

    meta = extract_video_metadata(video.video_file.path)
    if not meta.get("valid"):
        delete_video_and_files(video)
        return JsonResponse(
            {
                "ok": False,
                "error": "The uploaded file could not be decoded as a valid video stream.",
            },
            status=400,
        )

    video.fps = meta["fps"]
    video.total_frames = meta["total_frames"]
    video.width = meta["width"]
    video.height = meta["height"]
    video.duration_seconds = meta["duration_seconds"]
    video.save(
        update_fields=["fps", "total_frames", "width", "height", "duration_seconds"]
    )

    return JsonResponse({"ok": True, "data": _serialize_video_status(video)})


@login_required
@require_POST
def start_analysis_api(request, video_id):
    video = get_object_or_404(VideoUpload, pk=video_id, user=request.user)
    try:
        line_y = float(
            request.POST.get("counting_line_y_ratio", video.counting_line_y_ratio)
        )
    except (TypeError, ValueError):
        line_y = video.counting_line_y_ratio
    direction = request.POST.get(
        "counting_line_direction", video.counting_line_direction
    )

    job, created = enqueue_video_analysis(
        video=video,
        user=request.user,
        line_y_ratio=line_y,
        direction_mode=direction,
    )
    return JsonResponse(
        {
            "ok": True,
            "created": created,
            "data": _serialize_video_status(video),
        }
    )


@login_required
@require_POST
def cancel_analysis_api(request, job_id):
    job = get_object_or_404(ProcessingJob, pk=job_id, user=request.user)
    state = request_job_cancellation(job)
    return JsonResponse(
        {
            "ok": True,
            "state": state,
            "data": _serialize_video_status(job.video),
        }
    )


@login_required
def video_status_api(request, video_id):
    video = get_object_or_404(VideoUpload, pk=video_id, user=request.user)
    return JsonResponse({"ok": True, "data": _serialize_video_status(video)})


@login_required
def analysis_history_view(request):
    qs = VideoUpload.objects.filter(user=request.user).prefetch_related(
        "jobs", "analyses"
    )
    query = (request.GET.get("q") or "").strip()
    status_filter = (request.GET.get("status") or "").strip()
    density_filter = (request.GET.get("density") or "").strip()
    sort_by = (request.GET.get("sort") or "-uploaded_at").strip()

    if query:
        qs = qs.filter(
            Q(title__icontains=query) | Q(original_filename__icontains=query)
        )
    if status_filter in ("queued", "processing", "completed", "failed", "cancelled"):
        qs = qs.filter(jobs__status=status_filter).distinct()
    if density_filter in ("low", "medium", "high"):
        qs = qs.filter(analyses__density_level=density_filter).distinct()

    allowed_sorts = {
        "-uploaded_at",
        "uploaded_at",
        "title",
        "-title",
        "-file_size_bytes",
    }
    if sort_by not in allowed_sorts:
        sort_by = "-uploaded_at"
    qs = qs.order_by(sort_by)

    paginator = Paginator(qs, 10)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "videos/history.html",
        {
            "page_obj": page_obj,
            "query": query,
            "status_filter": status_filter,
            "density_filter": density_filter,
            "sort_by": sort_by,
            "active_nav": "history",
        },
    )


@login_required
def download_processed_video(request, video_id):
    video = get_object_or_404(VideoUpload, pk=video_id, user=request.user)
    if not video.processed_file or not os.path.exists(video.processed_file.path):
        raise Http404("Processed video file not found.")
    ext = Path(video.processed_file.path).suffix
    download_name = f"{Path(video.original_filename).stem}_analyzed{ext}"
    return FileResponse(
        open(video.processed_file.path, "rb"),
        as_attachment=True,
        filename=download_name,
    )


@login_required
@require_POST
def delete_video_view(request, video_id):
    video = get_object_or_404(VideoUpload, pk=video_id, user=request.user)
    active_job = video.jobs.filter(status="processing").first()
    if active_job:
        request_job_cancellation(active_job)
    title = video.title
    delete_video_and_files(video)
    messages.success(request, f"Deleted '{title}' and all associated analysis data.")
    return redirect("videos:history")


_RANGE_RE = re.compile(r"bytes=(\d+)-(\d*)")


def _iter_file_range(file_path: Path, offset: int, length: int, chunk_size: int = 65536):
    with open(file_path, "rb") as fh:
        fh.seek(offset)
        remaining = length
        while remaining > 0:
            data = fh.read(min(chunk_size, remaining))
            if not data:
                break
            remaining -= len(data)
            yield data


@login_required
def protected_media_view(request, file_path: str):
    """Serve uploaded/processed media securely in production with HTTP Range support."""
    media_root = Path(settings.MEDIA_ROOT).resolve()
    rel_clean = file_path.replace("\\", "/").lstrip("/")
    target = (media_root / rel_clean).resolve()

    # Prevent directory traversal outside MEDIA_ROOT
    try:
        target.relative_to(media_root)
    except ValueError as exc:
        raise Http404("Invalid media path.") from exc

    if not target.exists() or not target.is_file():
        raise Http404("Media file not found.")

    # Verify ownership (admins can inspect any; regular users only their own videos)
    if not request.user.is_superuser:
        owns_file = VideoUpload.objects.filter(user=request.user).filter(
            Q(video_file=rel_clean) | Q(processed_file=rel_clean)
        ).exists()
        if not owns_file:
            raise Http404("Media file not found.")

    ext = target.suffix.lower()
    mime_overrides = {
        ".webm": "video/webm",
        ".mp4": "video/mp4",
        ".avi": "video/x-msvideo",
        ".mov": "video/quicktime",
    }
    content_type = mime_overrides.get(ext) or mimetypes.guess_type(str(target))[0] or "application/octet-stream"
    file_size = target.stat().st_size

    range_header = request.META.get("HTTP_RANGE", "").strip()
    match = _RANGE_RE.match(range_header)
    if match:
        start = int(match.group(1))
        end = int(match.group(2)) if match.group(2) else file_size - 1
        end = min(end, file_size - 1)
        if start > end or start >= file_size:
            resp = HttpResponse(status=416)
            resp["Content-Range"] = f"bytes */{file_size}"
            return resp
        length = end - start + 1
        resp = StreamingHttpResponse(
            _iter_file_range(target, start, length),
            status=206,
            content_type=content_type,
        )
        resp["Content-Length"] = str(length)
        resp["Content-Range"] = f"bytes {start}-{end}/{file_size}"
        resp["Accept-Ranges"] = "bytes"
        return resp

    resp = FileResponse(open(target, "rb"), content_type=content_type)
    resp["Content-Length"] = str(file_size)
    resp["Accept-Ranges"] = "bytes"
    return resp
