"""URL patterns for traffic alerts."""

from django.urls import path

from . import views

app_name = "alerts"

urlpatterns = [
    path("alerts/", views.alerts_list_view, name="list"),
    path("alerts/ack/<int:alert_id>/", views.acknowledge_alert_view, name="acknowledge"),
    path("alerts/ack-all/", views.acknowledge_all_alerts_view, name="acknowledge_all"),
]
