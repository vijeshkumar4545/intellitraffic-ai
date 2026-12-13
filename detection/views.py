"""Vehicle Monitoring view displaying unique tracked vehicles from SQLite."""

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Avg, Count, Q
from django.shortcuts import render

from videos.models import VideoUpload

from .models import VehicleDetection


@login_required
def vehicle_monitoring_view(request):
    qs = VehicleDetection.objects.filter(
        analysis__user=request.user
    ).select_related("analysis", "analysis__video")

    video_id = (request.GET.get("video") or "").strip()
    category = (request.GET.get("category") or "").strip()
    direction = (request.GET.get("direction") or "").strip()
    crossed = (request.GET.get("crossed") or "").strip()
    search = (request.GET.get("q") or "").strip()

    if video_id.isdigit():
        qs = qs.filter(analysis__video_id=int(video_id))
    if category in ("car", "motorcycle", "bus", "truck", "bicycle"):
        qs = qs.filter(category=category)
    if direction in ("inbound", "outbound", "unknown"):
        qs = qs.filter(direction=direction)
    if crossed == "yes":
        qs = qs.filter(crossed_line=True)
    elif crossed == "no":
        qs = qs.filter(crossed_line=False)
    if search:
        if search.isdigit():
            qs = qs.filter(
                Q(track_id=int(search))
                | Q(analysis__video__title__icontains=search)
            )
        else:
            qs = qs.filter(
                Q(category__icontains=search)
                | Q(analysis__video__title__icontains=search)
            )

    summary = qs.aggregate(
        total_tracks=Count("id"),
        avg_conf=Avg("confidence"),
    )
    crossed_count = qs.filter(crossed_line=True).count()

    paginator = Paginator(qs.order_by("-detected_at", "track_id"), 20)
    page_obj = paginator.get_page(request.GET.get("page"))

    user_videos = VideoUpload.objects.filter(
        user=request.user, analyses__isnull=False
    ).distinct()

    return render(
        request,
        "detection/monitoring.html",
        {
            "page_obj": page_obj,
            "videos": user_videos,
            "summary": summary,
            "crossed_count": crossed_count,
            "filters": {
                "video": video_id,
                "category": category,
                "direction": direction,
                "crossed": crossed,
                "q": search,
            },
            "active_nav": "monitoring",
        },
    )
