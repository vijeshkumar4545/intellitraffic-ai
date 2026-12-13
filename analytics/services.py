"""Query and aggregation services for traffic analytics, density, and CSV reports."""

from __future__ import annotations

import csv
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from django.db.models import Avg, Count, Max, Sum
from django.db.models.functions import TruncDate, TruncHour, TruncWeek
from django.http import HttpResponse
from django.utils import timezone

from alerts.models import Alert
from detection.models import TrafficRecord, VehicleDetection
from videos.models import AnalysisResult


CATEGORY_FIELD_MAP = {
    "car": "car_count",
    "motorcycle": "motorcycle_count",
    "bus": "bus_count",
    "truck": "truck_count",
    "bicycle": "bicycle_count",
}


def parse_analytics_filters(params) -> Dict[str, str]:
    return {
        "date_from": (params.get("date_from") or "").strip(),
        "date_to": (params.get("date_to") or "").strip(),
        "category": (params.get("category") or "").strip(),
        "analysis_id": (params.get("analysis_id") or "").strip(),
        "granularity": (params.get("granularity") or "hourly").strip(),
    }


def _apply_analysis_filters(qs, filters: Dict[str, str]):
    if filters.get("date_from"):
        try:
            dt_from = datetime.strptime(filters["date_from"], "%Y-%m-%d").date()
            qs = qs.filter(created_at__date__gte=dt_from)
        except ValueError:
            pass
    if filters.get("date_to"):
        try:
            dt_to = datetime.strptime(filters["date_to"], "%Y-%m-%d").date()
            qs = qs.filter(created_at__date__lte=dt_to)
        except ValueError:
            pass
    if filters.get("analysis_id", "").isdigit():
        qs = qs.filter(pk=int(filters["analysis_id"]))
    return qs


def build_traffic_analytics_payload(user, filters: Dict[str, str]) -> dict:
    """Compute filtered charts, comparisons, and summaries directly from SQLite."""
    analyses = _apply_analysis_filters(
        AnalysisResult.objects.filter(user=user).select_related("video"),
        filters,
    )

    category = filters.get("category", "")
    granularity = filters.get("granularity", "hourly")
    if granularity not in ("hourly", "daily", "weekly"):
        granularity = "hourly"

    trunc_fn = {
        "hourly": TruncHour("created_at"),
        "daily": TruncDate("created_at"),
        "weekly": TruncWeek("created_at"),
    }[granularity]

    selected_field = CATEGORY_FIELD_MAP.get(category, "total_vehicles")

    agg = analyses.aggregate(
        analyses_count=Count("id"),
        all_vehicles_sum=Sum("total_vehicles"),
        selected_vehicles_sum=Sum(selected_field),
        cars=Sum("car_count"),
        motorcycles=Sum("motorcycle_count"),
        buses=Sum("bus_count"),
        trucks=Sum("truck_count"),
        bicycles=Sum("bicycle_count"),
        avg_density=Avg("average_density_score"),
        peak_density=Max("peak_density_score"),
        high_events=Sum("high_density_events"),
    )

    # Historical comparison: compare filtered set against overall user baseline
    baseline = AnalysisResult.objects.filter(user=user).aggregate(
        avg_vehicles=Avg("total_vehicles"),
        avg_density=Avg("average_density_score"),
    )
    filtered_avg_vehicles = (
        round((agg["all_vehicles_sum"] or 0) / agg["analyses_count"], 1)
        if agg["analyses_count"]
        else 0.0
    )
    baseline_avg_vehicles = round(baseline["avg_vehicles"] or 0.0, 1)
    delta_pct = 0.0
    if baseline_avg_vehicles > 0:
        delta_pct = round(
            ((filtered_avg_vehicles - baseline_avg_vehicles) / baseline_avg_vehicles)
            * 100.0,
            1,
        )

    # Time-series aggregation
    series_rows = (
        analyses.annotate(bucket=trunc_fn)
        .values("bucket")
        .annotate(
            total=Sum(selected_field),
            cars=Sum("car_count"),
            motorcycles=Sum("motorcycle_count"),
            buses=Sum("bus_count"),
            trucks=Sum("truck_count"),
            bicycles=Sum("bicycle_count"),
            avg_density=Avg("average_density_score"),
        )
        .order_by("bucket")
    )

    labels: List[str] = []
    totals: List[int] = []
    density_trend: List[float] = []
    fmt = "%Y-%m-%d %H:00" if granularity == "hourly" else "%Y-%m-%d"
    for row in series_rows:
        b = row["bucket"]
        if b is None:
            continue
        labels.append(b.strftime(fmt))
        totals.append(int(row["total"] or 0))
        density_trend.append(round(float(row["avg_density"] or 0.0), 1))

    # Video-to-video comparison (up to 10 most recent matching analyses)
    comp_rows = list(analyses.order_by("-created_at")[:10])
    comp_rows.reverse()
    comp_labels = [f"{a.video.title[:18]} (#{a.pk})" for a in comp_rows]
    if category in CATEGORY_FIELD_MAP:
        comp_values = [getattr(a, CATEGORY_FIELD_MAP[category]) for a in comp_rows]
    else:
        comp_values = [a.total_vehicles for a in comp_rows]

    return {
        "summary": {
            "analyses_count": agg["analyses_count"] or 0,
            "total_vehicles": agg["selected_vehicles_sum"] or 0,
            "all_vehicles": agg["all_vehicles_sum"] or 0,
            "cars": agg["cars"] or 0,
            "motorcycles": agg["motorcycles"] or 0,
            "buses": agg["buses"] or 0,
            "trucks": agg["trucks"] or 0,
            "bicycles": agg["bicycles"] or 0,
            "avg_density": round(float(agg["avg_density"] or 0.0), 1),
            "peak_density": round(float(agg["peak_density"] or 0.0), 1),
            "high_events": agg["high_events"] or 0,
            "filtered_avg_vehicles": filtered_avg_vehicles,
            "baseline_avg_vehicles": baseline_avg_vehicles,
            "delta_pct": delta_pct,
        },
        "charts": {
            "time_labels": labels,
            "time_totals": totals,
            "time_density": density_trend,
            "category_distribution": [
                agg["cars"] or 0,
                agg["motorcycles"] or 0,
                agg["buses"] or 0,
                agg["trucks"] or 0,
                agg["bicycles"] or 0,
            ],
            "comp_labels": comp_labels,
            "comp_values": comp_values,
        },
        "analyses": list(analyses.order_by("-created_at")[:25]),
    }


def build_density_payload(user, filters: Dict[str, str]) -> dict:
    """Compute density timeline and Low/Medium/High distributions."""
    analyses = _apply_analysis_filters(
        AnalysisResult.objects.filter(user=user).select_related("video"),
        filters,
    )
    records = TrafficRecord.objects.filter(analysis__in=analyses).order_by(
        "recorded_at", "timestamp_offset_seconds"
    )

    level_counts = {"low": 0, "medium": 0, "high": 0}
    for row in records.values("density_level").annotate(c=Count("id")):
        if row["density_level"] in level_counts:
            level_counts[row["density_level"]] = row["c"]

    sample_list = list(records[:150])
    timeline_labels = [
        f"{r.analysis.video.title[:12]} @ {r.timestamp_offset_seconds:.0f}s"
        for r in sample_list
    ]
    density_scores = [round(r.density_score, 1) for r in sample_list]
    occupancy_pcts = [round(r.occupancy_ratio * 100.0, 2) for r in sample_list]
    active_counts = [r.active_vehicles_count for r in sample_list]

    agg = records.aggregate(
        avg_score=Avg("density_score"),
        max_score=Max("density_score"),
        avg_occ=Avg("occupancy_ratio"),
        max_active=Max("active_vehicles_count"),
    )

    return {
        "summary": {
            "total_samples": records.count(),
            "avg_score": round(float(agg["avg_score"] or 0.0), 1),
            "max_score": round(float(agg["max_score"] or 0.0), 1),
            "avg_occupancy_pct": round(float(agg["avg_occ"] or 0.0) * 100.0, 2),
            "max_active": agg["max_active"] or 0,
            "level_counts": level_counts,
        },
        "charts": {
            "labels": timeline_labels,
            "density_scores": density_scores,
            "occupancy_pcts": occupancy_pcts,
            "active_counts": active_counts,
            "level_distribution": [
                level_counts["low"],
                level_counts["medium"],
                level_counts["high"],
            ],
        },
        "recent_analyses": list(analyses.order_by("-created_at")[:15]),
    }


def export_csv_response(filename: str, headers: List[str], rows: List[List]) -> HttpResponse:
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    writer = csv.writer(response)
    writer.writerow(headers)
    writer.writerows(rows)
    return response


def build_reports_context(user) -> dict:
    analyses = AnalysisResult.objects.filter(user=user).select_related("video")
    daily_rows = (
        analyses.annotate(day=TruncDate("created_at"))
        .values("day")
        .annotate(
            videos_count=Count("id"),
            total_vehicles=Sum("total_vehicles"),
            cars=Sum("car_count"),
            motorcycles=Sum("motorcycle_count"),
            buses=Sum("bus_count"),
            trucks=Sum("truck_count"),
            bicycles=Sum("bicycle_count"),
            avg_density=Avg("average_density_score"),
            high_events=Sum("high_density_events"),
        )
        .order_by("-day")[:30]
    )
    congestion_alerts = (
        Alert.objects.filter(user=user)
        .select_related("video", "analysis")
        .order_by("-created_at")[:25]
    )
    category_totals = analyses.aggregate(
        cars=Sum("car_count"),
        motorcycles=Sum("motorcycle_count"),
        buses=Sum("bus_count"),
        trucks=Sum("truck_count"),
        bicycles=Sum("bicycle_count"),
        total=Sum("total_vehicles"),
    )
    return {
        "daily_rows": list(daily_rows),
        "congestion_alerts": list(congestion_alerts),
        "category_totals": category_totals,
        "total_analyses": analyses.count(),
    }
