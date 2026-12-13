"""URL patterns for the Overview dashboard."""

from django.urls import path

from .views import overview_status_api, overview_view

app_name = "dashboard"

urlpatterns = [
    path("", overview_view, name="overview"),
    path("api/overview-status/", overview_status_api, name="api_status"),
]
