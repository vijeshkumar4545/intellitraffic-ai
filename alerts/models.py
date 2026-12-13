"""Models for traffic congestion and high-density alerts."""

from django.conf import settings
from django.db import models

from videos.models import AnalysisResult, VideoUpload


class Alert(models.Model):
    """Alert generated automatically from real video traffic analysis results."""

    SEVERITY_CHOICES = [
        ("info", "Info"),
        ("warning", "Warning"),
        ("critical", "Critical"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="traffic_alerts",
    )
    video = models.ForeignKey(
        VideoUpload, on_delete=models.CASCADE, related_name="alerts"
    )
    analysis = models.ForeignKey(
        AnalysisResult, on_delete=models.CASCADE, related_name="alerts"
    )
    alert_type = models.CharField(max_length=40, default="high_density")
    severity = models.CharField(
        max_length=16, choices=SEVERITY_CHOICES, default="warning", db_index=True
    )
    title = models.CharField(max_length=180)
    message = models.TextField()
    density_level = models.CharField(max_length=16, default="high")
    vehicle_count = models.IntegerField(default=0)
    timestamp_offset_seconds = models.FloatField(default=0.0)
    is_acknowledged = models.BooleanField(default=False, db_index=True)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"[{self.severity.upper()}] {self.title}"
