"""URL patterns for video upload, analysis, status polling, and history."""

from django.urls import path

from . import views

app_name = "videos"

urlpatterns = [
    path("videos/analysis/", views.video_analysis_view, name="analysis"),
    path("videos/analysis/<int:video_id>/", views.video_analysis_view, name="analysis_detail"),
    path("videos/history/", views.analysis_history_view, name="history"),
    path("videos/download/<int:video_id>/", views.download_processed_video, name="download"),
    path("videos/delete/<int:video_id>/", views.delete_video_view, name="delete"),
    path("videos/api/upload/", views.upload_video_api, name="api_upload"),
    path("videos/api/start/<int:video_id>/", views.start_analysis_api, name="api_start"),
    path("videos/api/cancel/<int:job_id>/", views.cancel_analysis_api, name="api_cancel"),
    path("videos/api/status/<int:video_id>/", views.video_status_api, name="api_status"),
]
