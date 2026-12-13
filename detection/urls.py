"""URL routes for vehicle monitoring."""

from django.urls import path

from .views import vehicle_monitoring_view

app_name = "detection"

urlpatterns = [
    path("monitoring/", vehicle_monitoring_view, name="monitoring"),
]
