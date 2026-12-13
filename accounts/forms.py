"""Forms for user authentication and system AI/density configuration."""

from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from .models import SystemSettings


class DarkLoginForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control bg-dark-input"


class RegisterForm(UserCreationForm):
    email = forms.EmailField(required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control bg-dark-input"


class SystemSettingsForm(forms.ModelForm):
    class Meta:
        model = SystemSettings
        fields = [
            "model_variant",
            "confidence_threshold",
            "nms_threshold",
            "frame_skip",
            "max_output_width",
            "low_max_vehicles",
            "medium_max_vehicles",
            "medium_occupancy_threshold",
            "high_occupancy_threshold",
        ]
        widgets = {
            "model_variant": forms.Select(attrs={"class": "form-select bg-dark-input"}),
            "confidence_threshold": forms.NumberInput(
                attrs={
                    "class": "form-control bg-dark-input",
                    "step": "0.05",
                    "min": "0.10",
                    "max": "0.90",
                }
            ),
            "nms_threshold": forms.NumberInput(
                attrs={
                    "class": "form-control bg-dark-input",
                    "step": "0.05",
                    "min": "0.15",
                    "max": "0.85",
                }
            ),
            "frame_skip": forms.NumberInput(
                attrs={
                    "class": "form-control bg-dark-input",
                    "min": "1",
                    "max": "15",
                }
            ),
            "max_output_width": forms.Select(
                choices=[(640, "640px (Fastest CPU)"), (960, "960px (Balanced)"), (1280, "1280px (HD)")],
                attrs={"class": "form-select bg-dark-input"},
            ),
            "low_max_vehicles": forms.NumberInput(
                attrs={"class": "form-control bg-dark-input", "min": "1", "max": "50"}
            ),
            "medium_max_vehicles": forms.NumberInput(
                attrs={"class": "form-control bg-dark-input", "min": "2", "max": "100"}
            ),
            "medium_occupancy_threshold": forms.NumberInput(
                attrs={
                    "class": "form-control bg-dark-input",
                    "step": "0.02",
                    "min": "0.02",
                    "max": "0.80",
                }
            ),
            "high_occupancy_threshold": forms.NumberInput(
                attrs={
                    "class": "form-control bg-dark-input",
                    "step": "0.02",
                    "min": "0.05",
                    "max": "0.95",
                }
            ),
        }

    def clean(self):
        cleaned = super().clean()
        low_v = cleaned.get("low_max_vehicles", 5)
        med_v = cleaned.get("medium_max_vehicles", 12)
        med_occ = cleaned.get("medium_occupancy_threshold", 0.12)
        high_occ = cleaned.get("high_occupancy_threshold", 0.25)

        if med_v <= low_v:
            self.add_error(
                "medium_max_vehicles",
                "Medium vehicle threshold must be greater than Low threshold.",
            )
        if high_occ <= med_occ:
            self.add_error(
                "high_occupancy_threshold",
                "High occupancy threshold must be greater than Medium occupancy threshold.",
            )
        return cleaned
