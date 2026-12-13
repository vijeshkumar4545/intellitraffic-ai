"""Views for Traffic Analytics, Density Analysis, Reports, and CSV exports."""

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render

from alerts.models import Alert
from detection.models import VehicleDetection
from videos.models import AnalysisResult

from .services import (
    _apply_analysis_filters,
    build_density_payload,
    build_reports_context,
    build_traffic_analytics_payload,
    export_csv_response,
    parse_analytics_filters,
)


@login_required
def traffic_analytics_view(request):
    filters = parse_analytics_filters(request.GET)
    payload = build_traffic_analytics_payload(request.user, filters)
    all_analyses = (
        AnalysisResult.objects.filter(user=request.user)
        .select_related("video")
        .order_by("-created_at")
    )
    return render(
        request,
        "analytics/traffic_analytics.html",
        {
            "filters": filters,
            "summary": payload["summary"],
            "charts": payload["charts"],
            "analyses_list": payload["analyses"],
            "all_analyses": all_analyses,
            "active_nav": "analytics",
        },
    )


@login_required
def traffic_analytics_api(request):
    filters = parse_analytics_filters(request.GET)
    payload = build_traffic_analytics_payload(request.user, filters)
    return JsonResponse(
        {
            "ok": True,
            "summary": payload["summary"],
            "charts": payload["charts"],
        }
    )


@login_required
def density_analysis_view(request):
    filters = parse_analytics_filters(request.GET)
    payload = build_density_payload(request.user, filters)
    all_analyses = (
        AnalysisResult.objects.filter(user=request.user)
        .select_related("video")
        .order_by("-created_at")
    )
    return render(
        request,
        "analytics/density_analysis.html",
        {
            "filters": filters,
            "summary": payload["summary"],
            "charts": payload["charts"],
            "recent_analyses": payload["recent_analyses"],
            "all_analyses": all_analyses,
            "active_nav": "density",
        },
    )


@login_required
def reports_view(request):
    ctx = build_reports_context(request.user)
    ctx["active_nav"] = "reports"
    return render(request, "analytics/reports.html", ctx)


@login_required
def export_analytics_csv(request):
    filters = parse_analytics_filters(request.GET)
    report_type = (request.GET.get("type") or "analyses").strip()

    if report_type == "detections":
        qs = VehicleDetection.objects.filter(analysis__user=request.user).select_related(
            "analysis", "analysis__video"
        )
        if filters.get("analysis_id", "").isdigit():
            qs = qs.filter(analysis_id=int(filters["analysis_id"]))
        if filters.get("category"):
            qs = qs.filter(category=filters["category"])
        headers = [
            "Analysis ID",
            "Video Title",
            "Track ID",
            "Category",
            "Confidence",
            "Crossed Line",
            "Direction",
            "First Frame",
            "Last Frame",
            "Timestamp Offset (s)",
        ]
        rows = [
            [
                d.analysis_id,
                d.analysis.video.title,
                d.track_id,
                d.category,
                f"{d.confidence:.3f}",
                "Yes" if d.crossed_line else "No",
                d.direction,
                d.first_seen_frame,
                d.last_seen_frame,
                d.timestamp_offset_seconds,
            ]
            for d in qs.order_by("-analysis_id", "track_id")[:5000]
        ]
        return export_csv_response("intellitraffic_vehicle_detections.csv", headers, rows)

    if report_type == "alerts":
        qs = Alert.objects.filter(user=request.user).select_related("video", "analysis")
        headers = [
            "Alert ID",
            "Created At",
            "Video Title",
            "Severity",
            "Type",
            "Title",
            "Density Level",
            "Vehicle Count",
            "Timestamp Offset (s)",
            "Acknowledged",
        ]
        rows = [
            [
                a.pk,
                a.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                a.video.title,
                a.severity,
                a.alert_type,
                a.title,
                a.density_level,
                a.vehicle_count,
                a.timestamp_offset_seconds,
                "Yes" if a.is_acknowledged else "No",
            ]
            for a in qs.order_by("-created_at")[:5000]
        ]
        return export_csv_response("intellitraffic_alerts_report.csv", headers, rows)

    if report_type == "daily":
        ctx = build_reports_context(request.user)
        headers = [
            "Date",
            "Analyses Count",
            "Total Vehicles",
            "Cars",
            "Motorcycles",
            "Buses",
            "Trucks",
            "Bicycles",
            "Avg Density Score",
            "High Density Events",
        ]
        rows = [
            [
                r["day"].strftime("%Y-%m-%d") if r["day"] else "",
                r["videos_count"],
                r["total_vehicles"] or 0,
                r["cars"] or 0,
                r["motorcycles"] or 0,
                r["buses"] or 0,
                r["trucks"] or 0,
                r["bicycles"] or 0,
                round(float(r["avg_density"] or 0.0), 1),
                r["high_events"] or 0,
            ]
            for r in ctx["daily_rows"]
        ]
        return export_csv_response("intellitraffic_daily_report.csv", headers, rows)

    analyses = _apply_analysis_filters(
        AnalysisResult.objects.filter(user=request.user).select_related("video"),
        filters,
    ).order_by("-created_at")
    headers = [
        "Analysis ID",
        "Video Title",
        "Created At",
        "Total Vehicles",
        "Cars",
        "Motorcycles",
        "Buses",
        "Trucks",
        "Bicycles",
        "Inbound",
        "Outbound",
        "Avg Density Score",
        "Peak Density Score",
        "Density Level",
        "High Density Events",
        "Model Used",
        "Analysis Duration (s)",
        "Processing FPS",
    ]
    rows = [
        [
            a.pk,
            a.video.title,
            a.created_at.strftime("%Y-%m-%d %H:%M:%S"),
            a.total_vehicles,
            a.car_count,
            a.motorcycle_count,
            a.bus_count,
            a.truck_count,
            a.bicycle_count,
            a.inbound_count,
            a.outbound_count,
            a.average_density_score,
            a.peak_density_score,
            a.density_level,
            a.high_density_events,
            a.model_used,
            a.analysis_duration_seconds,
            a.processing_fps,
        ]
        for a in analyses[:5000]
    ]
    return export_csv_response("intellitraffic_analyses_report.csv", headers, rows)
