"""Views for managing congestion and high-density traffic alerts."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import Alert


@login_required
def alerts_list_view(request):
    qs = Alert.objects.filter(user=request.user).select_related("video", "analysis")

    severity = (request.GET.get("severity") or "").strip()
    ack = (request.GET.get("ack") or "").strip()
    search = (request.GET.get("q") or "").strip()

    if severity in ("info", "warning", "critical"):
        qs = qs.filter(severity=severity)
    if ack == "unacknowledged":
        qs = qs.filter(is_acknowledged=False)
    elif ack == "acknowledged":
        qs = qs.filter(is_acknowledged=True)
    if search:
        qs = qs.filter(
            Q(title__icontains=search)
            | Q(message__icontains=search)
            | Q(video__title__icontains=search)
        )

    counts = {
        "total": Alert.objects.filter(user=request.user).count(),
        "unacknowledged": Alert.objects.filter(
            user=request.user, is_acknowledged=False
        ).count(),
        "critical": Alert.objects.filter(
            user=request.user, severity="critical", is_acknowledged=False
        ).count(),
    }

    paginator = Paginator(qs.order_by("-created_at"), 15)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "alerts/list.html",
        {
            "page_obj": page_obj,
            "counts": counts,
            "filters": {"severity": severity, "ack": ack, "q": search},
            "active_nav": "alerts",
        },
    )


@login_required
@require_POST
def acknowledge_alert_view(request, alert_id):
    alert = get_object_or_404(Alert, pk=alert_id, user=request.user)
    if not alert.is_acknowledged:
        alert.is_acknowledged = True
        alert.acknowledged_at = timezone.now()
        alert.save(update_fields=["is_acknowledged", "acknowledged_at"])
        messages.success(request, "Alert acknowledged.")
    return redirect(request.META.get("HTTP_REFERER") or "alerts:list")


@login_required
@require_POST
def acknowledge_all_alerts_view(request):
    updated = Alert.objects.filter(
        user=request.user, is_acknowledged=False
    ).update(is_acknowledged=True, acknowledged_at=timezone.now())
    messages.success(request, f"Acknowledged {updated} alert(s).")
    return redirect("alerts:list")
