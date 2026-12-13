"""Models for sampled traffic density records and unique tracked vehicles."""

from django.db import models

from videos.models import AnalysisResult


class TrafficRecord(models.Model):
    """Time-sampled traffic and density snapshot (avoiding per-frame SQLite writes)."""

    DENSITY_CHOICES = [
        ("low", "Low"),
        ("medium", "Medium"),
        ("high", "High"),
    ]

    analysis = models.ForeignKey(
        AnalysisResult, on_delete=models.CASCADE, related_name="traffic_records"
    )
    recorded_at = models.DateTimeField(db_index=True)
    timestamp_offset_seconds = models.FloatField(default=0.0)
    frame_number = models.IntegerField(default=0)
    active_vehicles_count = models.IntegerField(default=0)
    occupancy_ratio = models.FloatField(default=0.0)
    density_score = models.FloatField(default=0.0)
    density_level = models.CharField(
        max_length=16, choices=DENSITY_CHOICES, default="low"
    )
    car_count = models.IntegerField(default=0)
    motorcycle_count = models.IntegerField(default=0)
    bus_count = models.IntegerField(default=0)
    truck_count = models.IntegerField(default=0)
    bicycle_count = models.IntegerField(default=0)

    class Meta:
        ordering = ["timestamp_offset_seconds"]

    def __str__(self) -> str:
        return f"TrafficRecord t={self.timestamp_offset_seconds}s ({self.density_level})"


class VehicleDetection(models.Model):
    """One summary record per uniquely tracked vehicle ID in an analysis."""

    analysis = models.ForeignKey(
        AnalysisResult, on_delete=models.CASCADE, related_name="vehicle_detections"
    )
    track_id = models.IntegerField(db_index=True)
    category = models.CharField(max_length=32, db_index=True)
    confidence = models.FloatField(default=0.0)
    first_seen_frame = models.IntegerField(default=0)
    last_seen_frame = models.IntegerField(default=0)
    crossed_line = models.BooleanField(default=False)
    direction = models.CharField(max_length=16, default="unknown")
    timestamp_offset_seconds = models.FloatField(default=0.0)
    detected_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["track_id"]

    def __str__(self) -> str:
        return f"Track #{self.track_id} ({self.category}, conf={self.confidence:.2f})"
