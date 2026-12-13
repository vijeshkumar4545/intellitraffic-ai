"""Database aggregation services for the Overview Dashboard."""

from django.db.models import Avg, Count, Sum
from django.db.models.functions import TruncHour

from alerts.models import Alert
from detection.services.worker_runner import is_worker_alive
from videos.models import AnalysisResult, ProcessingJob


def build_overview_data(user) -> dict:
    analyses = AnalysisResult.objects.filter(user=user).select_related("video")

    agg = analyses.aggregate(
        total_vehicles=Sum("total_vehicles"),
        total_cars=Sum("car_count"),
        total_motorcycles=Sum("motorcycle_count"),
        total_buses=Sum("bus_count"),
        total_trucks=Sum("truck_count"),
        total_bicycles=Sum("bicycle_count"),
        avg_density=Avg("average_density_score"),
        high_events=Sum("high_density_events"),
        analyses_count=Count("id"),
    )

    avg_density = round(float(agg["avg_density"] or 0.0), 1)
    if avg_density >= 65.0:
        avg_density_level = "high"
    elif avg_density >= 35.0:
        avg_density_level = "medium"
    else:
        avg_density_level = "low"

    kpis = {
        "total_vehicles": agg["total_vehicles"] or 0,
        "total_cars": agg["total_cars"] or 0,
        "total_motorcycles": agg["total_motorcycles"] or 0,
        "total_buses": agg["total_buses"] or 0,
        "total_trucks": agg["total_trucks"] or 0,
        "total_bicycles": agg["total_bicycles"] or 0,
        "avg_density": avg_density,
        "avg_density_level": avg_density_level,
        "high_events": agg["high_events"] or 0,
        "analyses_count": agg["analyses_count"] or 0,
    }

    # Hourly aggregation for Hourly Traffic Bar Chart & Traffic Density Trend Chart
    hourly_rows = (
        analyses.annotate(hour=TruncHour("created_at"))
        .values("hour")
        .annotate(
            vehicles=Sum("total_vehicles"),
            density=Avg("average_density_score"),
        )
        .order_by("hour")[:24]
    )

    hourly_labels = []
    hourly_counts = []
    density_trend = []
    for row in hourly_rows:
        if row["hour"] is None:
            continue
        hourly_labels.append(row["hour"].strftime("%m-%d %H:00"))
        hourly_counts.append(int(row["vehicles"] or 0))
        density_trend.append(round(float(row["density"] or 0.0), 1))

    # Vehicle count comparison across up to 8 recent analyses
    recent_for_comp = list(analyses.order_by("-created_at")[:8])
    recent_for_comp.reverse()
    comp_labels = [f"{a.video.title[:16]} (#{a.pk})" for a in recent_for_comp]
    comp_cars = [a.car_count for a in recent_for_comp]
    comp_heavy = [a.bus_count + a.truck_count for a in recent_for_comp]
    comp_two_wheel = [a.motorcycle_count + a.bicycle_count for a in recent_for_comp]

    active_job = (
        ProcessingJob.objects.filter(
            user=user, status__in=["processing", "queued"]
        )
        .select_related("video")
        .order_by("-created_at")
        .first()
    )

    recent_analyses = list(analyses.order_by("-created_at")[:6])
    recent_alerts = list(
        Alert.objects.filter(user=user)
        .select_related("video")
        .order_by("-created_at")[:5]
    )

    charts = {
        "distribution": [
            kpis["total_cars"],
            kpis["total_motorcycles"],
            kpis["total_buses"],
            kpis["total_trucks"],
            kpis["total_bicycles"],
        ],
        "hourly_labels": hourly_labels,
        "hourly_counts": hourly_counts,
        "density_trend": density_trend,
        "comp_labels": comp_labels,
        "comp_cars": comp_cars,
        "comp_heavy": comp_heavy,
        "comp_two_wheel": comp_two_wheel,
    }

    return {
        "kpis": kpis,
        "charts": charts,
        "recent_analyses": recent_analyses,
        "recent_alerts": recent_alerts,
        "active_job": active_job,
        "worker_alive": is_worker_alive(),
    }
