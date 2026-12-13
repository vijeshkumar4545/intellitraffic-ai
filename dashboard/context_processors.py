"""Global template context for sidebar badges and active worker status."""

from alerts.models import Alert
from videos.models import ProcessingJob


def global_nav_context(request):
    if not request.user.is_authenticated:
        return {}
    unack_alerts = Alert.objects.filter(
        user=request.user, is_acknowledged=False
    ).count()
    active_jobs = ProcessingJob.objects.filter(
        user=request.user, status__in=["queued", "processing"]
    ).count()
    return {
        "nav_unack_alerts": unack_alerts,
        "nav_active_jobs": active_jobs,
    }
