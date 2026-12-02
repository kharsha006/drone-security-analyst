"""Drone Telemetry Monitor with status timeline, altitude/battery plots, map, and provenance."""
from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from dashboard.api_client import ApiError
from dashboard.components import (
    badge,
    empty_state,
    kpi_card,
    page_header,
    provenance_html,
    section_header,
    style_figure,
)
from dashboard.theme import PALETTE, sim_badge
from dashboard.timestamps import parse_timestamps


def render(api):
    page_header(
        "Drone Telemetry Monitor",
        "Flight state, position coordinates, altitude, battery progression, and monitoring-zone provenance",
        badge_html=badge("TIMESTAMP-ASSOCIATED FEED", "cyan"),
        breadcrumb="INVESTIGATION / TELEMETRY",
    )

    videos = api.get("/api/videos")
    video_ids = ["All videos"] + [v["video_id"] for v in videos]
    sel_vid = st.selectbox("Filter telemetry by video", video_ids)

    try:
        recs = api.get(
            "/api/telemetry",
            video_id=None if sel_vid == "All videos" else sel_vid,
            limit=1000,
        )
    except ApiError as exc:
        st.error(str(exc))
        return

    if not recs:
        empty_state(
            "No Telemetry Records Available",
            "No telemetry is attached to this video (e.g., Unknown / Unassigned footage does not fabricate flight telemetry).",
        )
        return

    if any(r.get("source") == "simulated" for r in recs):
        sim_badge("SIMULATED TELEMETRY — no real drone hardware connected")

    latest = recs[-1]
    k1, k2, k3, k4, k5 = st.columns(5)
    with k1:
        kpi_card("Drone Status", latest.get("drone_status", "Unknown"),
                 f"Source: {latest.get('source', 'simulated')}", "telemetry", PALETTE["blue"])
    with k2:
        kpi_card("Altitude", f"{latest.get('altitude', 0):.1f} m",
                 f"Speed {latest.get('speed', 0):.2f} m/s" if latest.get("speed") is not None else "AGL",
                 "events", PALETTE["cyan"])
    with k3:
        bat = latest.get("battery_pct")
        kpi_card("Battery", f"{bat:.1f}%" if bat is not None else "N/A",
                 "Simulated drain" if bat is not None else "Pre-migration record", "shield",
                 PALETTE["success"] if (bat is None or bat > 35) else PALETTE["warning"])
    with k4:
        kpi_card("Coordinates", f"{latest['latitude']:.4f}, {latest['longitude']:.4f}",
                 f"Heading {latest.get('heading', 0):.0f}°", "target", PALETTE["info"])
    with k5:
        kpi_card("Monitoring Zone", latest.get("location") or "Unknown",
                 f"Source: {latest.get('location_source', 'simulated')}", "frames", PALETTE["warning"])

    st.markdown(provenance_html(latest.get("location"), latest.get("location_source")), unsafe_allow_html=True)

    df = pd.DataFrame(recs)
    df["parsed_ts"] = parse_timestamps(df["timestamp"])
    valid = df.dropna(subset=["parsed_ts"])

    c_l, c_r = st.columns(2)
    with c_l:
        section_header("Position Map", "Simulated or telemetry-provided coordinates")
        st.map(df.rename(columns={"latitude": "lat", "longitude": "lon"})[["lat", "lon"]])
        st.caption("Map tiles load in your browser; simulated coordinates do not represent live hardware GPS.")

    with c_r:
        section_header("Altitude & Battery History", "Asia/Kolkata local time")
        if not valid.empty:
            fig_a = px.line(valid, x="parsed_ts", y="altitude", markers=True,
                            color_discrete_sequence=[PALETTE["cyan"]])
            fig_a.update_layout(xaxis_title="Timestamp (Asia/Kolkata)", yaxis_title="Altitude (m)")
            st.plotly_chart(style_figure(fig_a, height=225), width="stretch")

            if "battery_pct" in valid and valid["battery_pct"].notna().any():
                fig_b = px.area(valid, x="parsed_ts", y="battery_pct",
                                color_discrete_sequence=[PALETTE["success"]])
                fig_b.update_layout(xaxis_title="Timestamp (Asia/Kolkata)", yaxis_title="Battery (%)")
                st.plotly_chart(style_figure(fig_b, height=205), width="stretch")

    if not valid.empty:
        section_header("Drone Status Timeline", "State progression across patrol")
        fig_s = px.scatter(
            valid, x="parsed_ts", y="drone_status", color="drone_status",
            hover_data=["location", "altitude", "speed"],
            color_discrete_sequence=[PALETTE["blue"], PALETTE["cyan"], PALETTE["warning"], PALETTE["success"]],
        )
        fig_s.update_layout(xaxis_title="Timestamp (Asia/Kolkata)", yaxis_title="Status", showlegend=False)
        st.plotly_chart(style_figure(fig_s, height=210), width="stretch")

    section_header("Telemetry History Log", f"{len(recs)} record(s)")
    cols = [c for c in [
        "timestamp", "location", "location_source", "drone_status", "altitude",
        "speed", "heading", "battery_pct", "latitude", "longitude", "source"
    ] if c in df.columns]
    st.dataframe(df[cols], width="stretch", hide_index=True)
