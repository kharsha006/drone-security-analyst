"""Event History page with SOC filters, timeline, cards, table, and evidence preview."""
from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from dashboard.api_client import ApiError
from dashboard.components import (
    badge,
    empty_state,
    kpi_card,
    navigate_to,
    page_header,
    provenance_html,
    section_header,
    severity_pill,
    style_figure,
)
from dashboard.theme import PALETTE
from dashboard.timestamps import parse_timestamps


def render(api):
    page_header(
        "Security Event History",
        "Chronological activity windows grouped by object class, monitoring zone, and ByteTrack continuity",
        badge_html=badge("EVIDENCE-LINKED EVENTS", "blue"),
        breadcrumb="INVESTIGATION / EVENT HISTORY",
    )

    videos = api.get("/api/videos")
    video_ids = ["All videos"] + [v["video_id"] for v in videos]

    f1, f2, f3, f4, f5 = st.columns(5)
    vid_sel = f1.selectbox("Video", video_ids)
    ev_type = f2.selectbox("Event type", ["All", "person_detection", "vehicle_observation",
                                          "loitering", "unusual_activity", "object_activity"])
    sev = f3.selectbox("Severity", ["All", "critical", "high", "medium", "low"])
    start_str = f4.text_input("Start ISO (optional)")
    end_str = f5.text_input("End ISO (optional)")

    try:
        events = api.get(
            "/api/events",
            video_id=None if vid_sel == "All videos" else vid_sel,
            event_type=None if ev_type == "All" else ev_type,
            severity=None if sev == "All" else sev,
            start=start_str or None,
            end=end_str or None,
            limit=1000,
        )
    except ApiError as exc:
        st.error(str(exc))
        return

    if not events:
        empty_state("No Matching Events", "No recorded events match the selected filters.")
        return

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        kpi_card("Total Events", len(events), "Matching criteria", "events", PALETTE["blue"])
    with k2:
        kpi_card("High / Critical", sum(1 for e in events if e.get("severity") in ("high", "critical")),
                 "Priority review", "alerts", PALETTE["critical"])
    with k3:
        kpi_card("Track-Grouped", sum(1 for e in events if e.get("grouping_basis") == "track_id"),
                 "ByteTrack ID continuity", "shield", PALETTE["success"])
    with k4:
        kpi_card("Time-Proximity", sum(1 for e in events if e.get("grouping_basis") != "track_id"),
                 "No tracker continuity", "target", PALETTE["warning"])

    df = pd.DataFrame(events)
    df["parsed_start"] = parse_timestamps(df["start_time"])
    valid_tl = df.dropna(subset=["parsed_start"])
    if not valid_tl.empty:
        section_header("Event Timeline", "Asia/Kolkata local time")
        fig = px.scatter(
            valid_tl, x="parsed_start", y="object_category",
            color="severity" if "severity" in valid_tl else "object_category",
            size="observation_count",
            hover_data=["event_id", "location", "video_id"],
            color_discrete_map={
                "critical": PALETTE["critical"], "high": PALETTE["critical"],
                "medium": PALETTE["warning"], "low": PALETTE["cyan"],
            },
        )
        fig.update_layout(xaxis_title="Timestamp (Asia/Kolkata)", yaxis_title="Object Class")
        st.plotly_chart(style_figure(fig, height=240), width="stretch")

    section_header("Event Log", f"{len(events)} record(s)")
    df["track_list"] = df["track_ids"].apply(lambda x: ", ".join(x) if x else "—") if "track_ids" in df else "—"
    df["frames_preview"] = df["frame_ids"].apply(lambda x: ", ".join(x[:4]) + ("…" if len(x) > 4 else ""))
    cols = [c for c in [
        "event_id", "video_id", "event_type", "severity", "start_time", "end_time",
        "object_category", "location", "location_source", "track_list", "frames_preview"
    ] if c in df.columns]
    st.dataframe(df[cols], width="stretch", hide_index=True)

    section_header("Event Evidence Inspector", "Inspect description, track IDs, and supporting frame")
    eid = st.selectbox("Select Event ID", df["event_id"])
    ev = next(e for e in events if e["event_id"] == eid)
    left, right = st.columns([2, 1])
    with left:
        st.markdown(
            f"<div class='soc-card'>"
            f"<div style='display:flex;justify-content:space-between;align-items:center;'>"
            f"<span class='mono'><strong>{ev['event_id']}</strong></span>"
            f"{severity_pill(ev.get('severity', 'low'))}"
            f"</div>"
            f"<div style='margin:6px 0;'>{provenance_html(ev.get('location'), ev.get('location_source'))}</div>"
            f"<div style='font-size:0.88rem;margin:6px 0;'>{ev['description']}</div>"
            f"<div class='mono' style='font-size:0.76rem;color:{PALETTE['secondary']};'>"
            f"Video: {ev.get('video_id') or 'N/A'} · Track IDs: {', '.join(ev.get('track_ids') or []) or 'none'} · "
            f"Observations: {ev['observation_count']} · Peak: {ev['max_simultaneous']}</div>"
            f"</div>",
            unsafe_allow_html=True,
        )
        fids = ev.get("frame_ids") or []
        if ev.get("video_id") and fids and st.button("Inspect Supporting Frame in Frame Explorer", key=f"ev_jump_{eid}"):
            navigate_to("Frame Explorer", video_id=ev["video_id"], frame_id=fids[0])
            st.rerun()
    with right:
        fids = ev.get("frame_ids") or []
        if fids:
            try:
                st.image(api.image(fids[0], annotated=True, max_width=480),
                         caption=f"Evidence: {fids[0]}", width="stretch")
            except ApiError:
                st.warning("Evidence frame unavailable")
