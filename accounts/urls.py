"""URL routes for authentication and system settings."""

from django.urls import path

from .views import UserLoginView, UserLogoutView, register_view, settings_view

app_name = "accounts"

urlpatterns = [
    path("accounts/login/", UserLoginView.as_view(), name="login"),
    path("accounts/logout/", UserLogoutView.as_view(), name="logout"),
    path("accounts/register/", register_view, name="register"),
    path("settings/", settings_view, name="settings"),
]
