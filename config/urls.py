"""Root URL configuration for IntelliTraffic AI."""

from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path, re_path

from videos.views import protected_media_view


def healthcheck_view(request):
    return JsonResponse({"status": "ok"})


urlpatterns = [
    path("health/", healthcheck_view, name="healthcheck"),
    path("admin/", admin.site.urls),
    path("", include("dashboard.urls")),
    path("", include("accounts.urls")),
    path("", include("videos.urls")),
    path("", include("detection.urls")),
    path("", include("analytics.urls")),
    path("", include("alerts.urls")),
    re_path(r"^media/(?P<file_path>.+)$", protected_media_view, name="protected_media"),
]
