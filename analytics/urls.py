"""URL routes for Traffic Analytics, Density Analysis, Reports, and CSV export."""

from django.urls import path

from . import views

app_name = "analytics"

urlpatterns = [
    path("analytics/", views.traffic_analytics_view, name="traffic"),
    path("analytics/api/data/", views.traffic_analytics_api, name="api_data"),
    path("density/", views.density_analysis_view, name="density"),
    path("analytics/reports/", views.reports_view, name="reports"),
    path("analytics/export/csv/", views.export_analytics_csv, name="export_csv"),
]
