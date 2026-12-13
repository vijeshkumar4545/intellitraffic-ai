"""Account & system-level AI/density configuration models."""

from django.conf import settings
from django.db import models


class SystemSettings(models.Model):
    """Singleton-style configuration for AI inference and density thresholds."""

    MODEL_CHOICES = [
        ("yolox_tiny", "YOLOX-Tiny (Balanced Accuracy, 416x416)"),
        ("yolox_nano", "YOLOX-Nano (Ultra-Lightweight CPU, 416x416)"),
    ]

    model_variant = models.CharField(
        max_length=32, choices=MODEL_CHOICES, default="yolox_tiny"
    )
    confidence_threshold = models.FloatField(default=0.35)
    nms_threshold = models.FloatField(default=0.45)
    frame_skip = models.PositiveSmallIntegerField(default=2)
    max_output_width = models.PositiveIntegerField(default=960)
    low_max_vehicles = models.PositiveSmallIntegerField(default=5)
    medium_max_vehicles = models.PositiveSmallIntegerField(default=12)
    medium_occupancy_threshold = models.FloatField(default=0.12)
    high_occupancy_threshold = models.FloatField(default=0.25)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_settings",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "System Settings"
        verbose_name_plural = "System Settings"

    def __str__(self) -> str:
        return f"Settings ({self.model_variant}, conf={self.confidence_threshold:.2f})"

    @classmethod
    def get_active(cls) -> "SystemSettings":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj
