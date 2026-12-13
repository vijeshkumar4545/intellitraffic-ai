"""Models for uploaded traffic videos, processing jobs, and analysis summaries."""

from django.conf import settings
from django.db import models


class VideoUpload(models.Model):
    """Stores metadata and file paths for uploaded and processed traffic videos."""

    DIRECTION_CHOICES = [
        ("both", "Both Directions"),
        ("inbound", "Inbound (Top to Bottom)"),
        ("outbound", "Outbound (Bottom to Top)"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="uploaded_videos",
    )
    title = models.CharField(max_length=200)
    original_filename = models.CharField(max_length=255)
    video_file = models.FileField(upload_to="uploads/%Y/%m/")
    processed_file = models.FileField(
        upload_to="processed/%Y/%m/", null=True, blank=True
    )
    file_size_bytes = models.BigIntegerField(default=0)
    duration_seconds = models.FloatField(default=0.0)
    fps = models.FloatField(default=0.0)
    width = models.IntegerField(default=0)
    height = models.IntegerField(default=0)
    total_frames = models.IntegerField(default=0)
    counting_line_y_ratio = models.FloatField(default=0.60)
    counting_line_direction = models.CharField(
        max_length=16, choices=DIRECTION_CHOICES, default="both"
    )
    uploaded_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-uploaded_at"]

    def __str__(self) -> str:
        return f"{self.title} ({self.original_filename})"

    @property
    def file_size_mb(self) -> float:
        return round(self.file_size_bytes / (1024 * 1024), 2)

    @property
    def latest_job(self):
        return self.jobs.order_by("-created_at").first()

    @property
    def latest_analysis(self):
        return self.analyses.order_by("-created_at").first()


class ProcessingJob(models.Model):
    """Tracks asynchronous background AI video processing status and progress."""

    STATUS_CHOICES = [
        ("queued", "Queued"),
        ("processing", "Processing"),
        ("completed", "Completed"),
        ("failed", "Failed"),
        ("cancelled", "Cancelled"),
    ]

    video = models.ForeignKey(
        VideoUpload, on_delete=models.CASCADE, related_name="jobs"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="processing_jobs",
    )
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default="queued", db_index=True
    )
    progress_percent = models.PositiveSmallIntegerField(default=0)
    current_frame = models.IntegerField(default=0)
    total_frames_to_process = models.IntegerField(default=0)
    cancel_requested = models.BooleanField(default=False)
    worker_pid = models.IntegerField(null=True, blank=True)
    error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Job #{self.pk} [{self.status}] - {self.video.title}"


class AnalysisResult(models.Model):
    """Aggregated vehicle counts, density metrics, and performance stats per analysis."""

    DENSITY_CHOICES = [
        ("low", "Low"),
        ("medium", "Medium"),
        ("high", "High"),
    ]

    video = models.ForeignKey(
        VideoUpload, on_delete=models.CASCADE, related_name="analyses"
    )
    job = models.OneToOneField(
        ProcessingJob, on_delete=models.CASCADE, related_name="result"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="analysis_results",
    )
    total_vehicles = models.IntegerField(default=0)
    car_count = models.IntegerField(default=0)
    motorcycle_count = models.IntegerField(default=0)
    bus_count = models.IntegerField(default=0)
    truck_count = models.IntegerField(default=0)
    bicycle_count = models.IntegerField(default=0)
    inbound_count = models.IntegerField(default=0)
    outbound_count = models.IntegerField(default=0)
    average_density_score = models.FloatField(default=0.0)
    peak_density_score = models.FloatField(default=0.0)
    density_level = models.CharField(
        max_length=16, choices=DENSITY_CHOICES, default="low", db_index=True
    )
    high_density_events = models.IntegerField(default=0)
    analysis_duration_seconds = models.FloatField(default=0.0)
    processing_fps = models.FloatField(default=0.0)
    model_used = models.CharField(max_length=64, default="yolox_tiny")
    confidence_threshold = models.FloatField(default=0.35)
    frame_skip = models.IntegerField(default=2)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Analysis #{self.pk} ({self.video.title}: {self.total_vehicles} vehicles)"
