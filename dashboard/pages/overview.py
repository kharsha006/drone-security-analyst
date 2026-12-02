"""Security Operations Command Center overview page."""
from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from dashboard.components import (
    CHART_COLORS,
    badge,
    empty_state,
    kpi_card,
    page_header,
    provenance_html,
    section_header,
    severity_pill,
    status_pill,
    style_figure,
)
from dashboard.theme import PALETTE, sim_badge
from dashboard.timestamps import parse_timestamps


def render(api):
    s = api.get("/api/stats")
    videos = api.get("/api/videos")
    events = api.get("/api/events", limit=1000)
    alerts = api.get("/api/alerts", limit=1000)
    zones = api.get("/api/zones")
    telemetry = api.get("/api/telemetry", limit=200)
    veh_analysis = api.get("/api/vehicles/analysis")

    active_alerts = [a for a in alerts if a.get("status", "new") != "resolved"]
    failed_v = sum(1 for v in videos if v.get("status") == "failed")
    header_badges = (
        badge("TZ: Asia/Kolkata", "info")
        + " "
        + badge("PIPELINE: DEGRADED" if failed_v else "PIPELINE: READY",
                "warning" if failed_v else "success")
    )
    page_header(
        "Security Operations Overview",
        "Real-time operational summary of indexed drone footage, vision detections, security events, and telemetry",
        badge_html=header_badges,
        breadcrumb="AERIAL INTELLIGENCE / COMMAND CENTER",
    )

    # Top KPI Strip (6 core SOC metrics)
    k = st.columns(6)
    with k[0]:
        kpi_card("Total Videos", s.get("videos", 0), "Registered footage", "video", PALETTE["blue"])
    with k[1]:
        kpi_card("Indexed Frames", s.get("frames", 0), "Searchable evidence", "frames", PALETTE["cyan"])
    with k[2]:
        kpi_card("Detected Objects", s.get("detections", 0), "Per-frame detections", "target", PALETTE["info"])
    with k[3]:
        va = veh_analysis if isinstance(veh_analysis, dict) else {}
        tracked_v = va.get("unique_tracked_vehicles", s.get("unique_tracked_vehicles", 0))
        kpi_card("Tracked Vehicles", tracked_v,
                 f"{va.get('total_vehicle_observations', s.get('vehicles', 0))} vehicle obs.",
                 "shield", PALETTE["cyan"])
    with k[4]:
        kpi_card("Security Events", s.get("events", 0), "Grouped activity", "events", PALETTE["blue"])
    with k[5]:
        kpi_card("Active Alerts", len(active_alerts), f"{s.get('alerts', 0)} total raised", "alerts",
                 PALETTE["critical"] if active_alerts else PALETTE["success"])

    # Row 1: Event Activity Timeline + Vehicle & Object Analytics
    c1, c2 = st.columns(2)
    with c1:
        section_header("Event Activity Timeline", "Hourly event distribution (Asia/Kolkata)")
        if events:
            df = pd.DataFrame(events)
            start_col = df["start_time"] if "start_time" in df else pd.Series(dtype=object)
            df["hour"] = parse_timestamps(start_col).dt.floor("h")
            df = df.dropna(subset=["hour"])
            if not df.empty:
                df["object_category"] = (
                    df["object_category"].fillna("unknown") if "object_category" in df else "unknown"
                )
                agg = df.groupby(["hour", "object_category"]).size().reset_index(name="events")
                fig = px.bar(
                    agg, x="hour", y="events", color="object_category",
                    color_discrete_sequence=CHART_COLORS,
                )
                fig.update_layout(xaxis_title="Hour (Asia/Kolkata)", yaxis_title="Events")
                st.plotly_chart(style_figure(fig, height=285), width="stretch")
            else:
                st.info("No events with valid timestamps recorded yet.")
        else:
            st.info("No events recorded yet.")

    with c2:
        section_header("Vehicle & Object Activity", "Per-frame detections vs. tracked continuity")
        by_class = s.get("by_class", {})
        if by_class:
            cdf = pd.DataFrame({"Class": list(by_class), "Count": list(by_class.values())}).sort_values(
                "Count", ascending=True
            )
            fig = px.bar(cdf, x="Count", y="Class", orientation="h", color="Class",
                         color_discrete_sequence=CHART_COLORS)
            fig.update_layout(showlegend=False, xaxis_title="Detections (Per-Frame)", yaxis_title="")
            st.plotly_chart(style_figure(fig, height=285), width="stretch")
        else:
            st.info("No detections recorded yet.")

    # Row 2: Recent Video Processing Activity + Recent Security Alerts
    r2_l, r2_r = st.columns(2)
    with r2_l:
        section_header("Recent Video Processing", f"{len(videos)} video(s)")
        if videos:
            for v in videos[-4:][::-1]:
                st.markdown(
                    f"""
                    <div class="soc-card">
                      <div style="display:flex;justify-content:space-between;align-items:center;">
                        <strong>{v['filename']}</strong>
                        {status_pill(v['status'])}
                      </div>
                      <div class="mono" style="font-size:0.76rem;color:{PALETTE['secondary']};margin-top:4px;">
                        {v['video_id']} · {v['duration_seconds']:.1f}s · {v.get('frames_indexed', 0)} frames ·
                        {v.get('detections_count', 0)} dets · {v.get('unique_tracked_vehicles', 0)} tracked vehicles
                      </div>
                      <div style="margin-top:6px;">{provenance_html(v.get('configured_zone'), v.get('location_source'))}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
        else:
            empty_state("No Videos Processed", "Upload footage in Video Analysis to begin.")

    with r2_r:
        section_header("Recent Security Alerts", f"{len(active_alerts)} active")
        if alerts:
            for a in alerts[-4:][::-1]:
                st.markdown(
                    f"""
                    <div class="soc-card">
                      <div style="display:flex;justify-content:space-between;align-items:center;">
                        <strong style="font-size:0.88rem;">{a.get('title') or a['alert_type']}</strong>
                        <div style="display:flex;gap:6px;">{severity_pill(a['severity'])} {status_pill(a.get('status', 'new'))}</div>
                      </div>
                      <div class="mono" style="font-size:0.75rem;color:{PALETTE['secondary']};margin-top:4px;">
                        {a['timestamp']} · {a.get('video_id') or 'N/A'}
                      </div>
                      <div style="font-size:0.80rem;color:{PALETTE['secondary']};margin-top:4px;">
                        {a['description'][:130]}{'…' if len(a['description']) > 130 else ''}
                      </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
        else:
            empty_state("Zero Security Alerts", "No recorded footage has satisfied any configured alert rule.")

    # Row 3: Monitoring-Zone Overview + Telemetry Summary & Map
    r3_l, r3_r = st.columns(2)
    with r3_l:
        section_header("Monitoring-Zone Overview", "Configured site labels & rule posture")
        if zones:
            z_rows = [{
                "Zone": z["name"],
                "Policy": "Restricted" if z.get("restricted") else "Monitored",
                "Provenance": z.get("source", "configured_zone"),
                "Coordinates": f"{z['latitude']:.4f}, {z['longitude']:.4f}" if z.get("latitude") is not None else "Unassigned",
            } for z in zones]
            st.dataframe(pd.DataFrame(z_rows), width="stretch", hide_index=True)
        else:
            empty_state("No Configured Zones", "Add zones in Video Analysis.")

    with r3_r:
        section_header("Drone Telemetry Summary", f"{len(telemetry)} record(s)")
        if telemetry:
            if any(t.get("source") == "simulated" for t in telemetry):
                sim_badge()
            latest = telemetry[-1]
            t_col1, t_col2 = st.columns([1, 1.3])
            with t_col1:
                st.markdown(
                    f"""
                    <div class="soc-card">
                      <div class="soc-kpi-label">Latest Feed</div>
                      <div style="font-size:1.05rem;font-weight:600;margin-top:4px;">{latest.get('drone_status', 'Unknown')}</div>
                      <div class="mono" style="font-size:0.76rem;color:{PALETTE['secondary']};margin-top:6px;">
                        Alt: {latest.get('altitude', 0):.1f} m<br>
                        Lat: {latest['latitude']:.5f}<br>
                        Lon: {latest['longitude']:.5f}<br>
                        Bat: {f"{latest['battery_pct']:.1f}%" if latest.get('battery_pct') is not None else 'N/A'}
                      </div>
                      <div style="margin-top:8px;">{provenance_html(latest.get('location'), latest.get('location_source'))}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with t_col2:
                tdf = pd.DataFrame(telemetry).rename(columns={"latitude": "lat", "longitude": "lon"})
                if {"lat", "lon"}.issubset(tdf.columns) and not tdf[["lat", "lon"]].dropna().empty:
                    st.map(tdf[["lat", "lon"]])
        else:
            empty_state("No Telemetry Linked", "Telemetry appears here when footage is processed with simulated or external telemetry.")
