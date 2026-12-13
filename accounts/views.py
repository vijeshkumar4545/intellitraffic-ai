"""Authentication and settings views."""

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.shortcuts import redirect, render

from detection.services.worker_runner import is_worker_alive

from .forms import DarkLoginForm, RegisterForm, SystemSettingsForm
from .models import SystemSettings


class UserLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = DarkLoginForm
    redirect_authenticated_user = True


class UserLogoutView(LogoutView):
    next_page = "accounts:login"


def register_view(request):
    if request.user.is_authenticated:
        return redirect("dashboard:overview")
    if request.method == "POST":
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, "Account created. Welcome to IntelliTraffic AI.")
            return redirect("dashboard:overview")
    else:
        form = RegisterForm()
    return render(request, "accounts/register.html", {"form": form})


@login_required
def settings_view(request):
    cfg = SystemSettings.get_active()
    if request.method == "POST":
        form = SystemSettingsForm(request.POST, instance=cfg)
        if form.is_valid():
            updated = form.save(commit=False)
            updated.updated_by = request.user
            updated.save()
            messages.success(
                request,
                "AI detection and density settings saved successfully.",
            )
            return redirect("accounts:settings")
    else:
        form = SystemSettingsForm(instance=cfg)

    return render(
        request,
        "accounts/settings.html",
        {
            "form": form,
            "settings_obj": cfg,
            "worker_alive": is_worker_alive(),
            "active_nav": "settings",
        },
    )
