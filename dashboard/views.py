"""Overview dashboard view and lightweight status polling API."""

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render

from .services import build_overview_data


@login_required
def overview_view(request):
    data = build_overview_data(request.user)
    data["active_nav"] = "overview"
    return render(request, "dashboard/overview.html", data)


@login_required
def overview_status_api(request):
    data = build_overview_data(request.user)
    job = data["active_job"]
    return JsonResponse(
        {
            "ok": True,
            "worker_alive": data["worker_alive"],
            "active_job": {
                "id": job.pk,
                "video_id": job.video_id,
                "video_title": job.video.title,
                "status": job.status,
                "progress_percent": job.progress_percent,
            }
            if job
            else None,
        }
    )
