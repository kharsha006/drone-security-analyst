"""Security Alerts triage workspace with status actions and cross-page evidence navigation."""
from __future__ import annotations

import pandas as pd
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
    status_pill,
)
from dashboard.theme import PALETTE


def render(api):
    page_header(
        "Security Alerts",
        "Evidence-backed rule triggers with acknowledgement, resolution, and frame-level audit links",
        badge_html=badge("RULE-BASED ENGINE", "success"),
        breadcrumb="INVESTIGATION / SECURITY ALERTS",
    )

    videos = api.get("/api/videos")
    video_ids = ["All videos"] + [v["video_id"] for v in videos]

    c1, c2, c3, c4 = st.columns(4)
    vid_sel = c1.selectbox("Video", video_ids)
    sev_sel = c2.selectbox("Severity", ["All", "critical", "high", "medium", "low"])
    status_sel = c3.selectbox("Status", ["All", "new", "acknowledged", "resolved"])
    type_sel = c4.selectbox("Rule type", [
        "All", "night_activity", "restricted_zone_entry", "loitering",
        "repeated_vehicle_observation", "sensitive_area_person", "unusual_activity",
    ])

    try:
        alerts = api.get(
            "/api/alerts",
            video_id=None if vid_sel == "All videos" else vid_sel,
            severity=None if sev_sel == "All" else sev_sel,
            status=None if status_sel == "All" else status_sel,
            alert_type=None if type_sel == "All" else type_sel,
            limit=1000,
        )
    except ApiError as exc:
        st.error(str(exc))
        return

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        kpi_card("Critical / High", sum(1 for a in alerts if a["severity"] in ("critical", "high")),
                 "Immediate review", "alerts", PALETTE["critical"])
    with k2:
        kpi_card("Medium / Low", sum(1 for a in alerts if a["severity"] in ("medium", "low")),
                 "Operational monitoring", "shield", PALETTE["warning"])
    with k3:
        kpi_card("Active (New / Ack)", sum(1 for a in alerts if a.get("status", "new") != "resolved"),
                 "Open queue", "events", PALETTE["blue"])
    with k4:
        kpi_card("Resolved", sum(1 for a in alerts if a.get("status") == "resolved"),
                 "Closed incidents", "check", PALETTE["success"])

    if not alerts:
        empty_state(
            "Zero Matching Security Alerts",
            "No recorded footage satisfied active alert rules under the selected filters.",
        )
        return

    section_header("Alert Queue", f"{len(alerts)} alert(s)")
    df = pd.DataFrame(alerts)
    df["evidence"] = df["supporting_frame_ids"].apply(lambda x: ", ".join(x[:4]) + ("…" if len(x) > 4 else ""))
    cols = [c for c in [
        "alert_id", "title", "severity", "alert_type", "status", "timestamp",
        "location", "location_source", "video_id", "event_id", "evidence"
    ] if c in df.columns]
    st.dataframe(df[cols], width="stretch", hide_index=True)

    section_header("Alert Triage & Evidence Navigation", "Acknowledge, resolve, or jump directly to source footage")
    sel_id = st.selectbox("Select Alert ID", [a["alert_id"] for a in alerts])
    a = next(x for x in alerts if x["alert_id"] == sel_id)
    fids = a.get("supporting_frame_ids") or []
    vid = a.get("video_id") or (fids[0].split("_F", 1)[0] if fids and "_F" in fids[0] else None)

    left, right = st.columns([2, 1])
    with left:
        st.markdown(
            f"<div class='soc-card'>"
            f"<div style='display:flex;justify-content:space-between;align-items:center;'>"
            f"<strong>{a.get('title') or a['alert_type']}</strong>"
            f"<div style='display:flex;gap:6px;'>{severity_pill(a['severity'])} {status_pill(a.get('status', 'new'))}</div>"
            f"</div>"
            f"<div class='mono' style='font-size:0.76rem;color:{PALETTE['secondary']};margin:6px 0;'>"
            f"ID: {a['alert_id']} · Time: {a['timestamp']} · Video: {vid or 'N/A'} · Event: {a.get('event_id') or 'N/A'}"
            f"</div>"
            f"<div style='margin-bottom:8px;'>{provenance_html(a.get('location'), a.get('location_source'))}</div>"
            f"<div style='font-size:0.88rem;'>{a['description']}</div>"
            f"</div>",
            unsafe_allow_html=True,
        )

        b1, b2, b3, b4 = st.columns(4)
        if b1.button("Acknowledge", key=f"al_ack_{sel_id}", type="primary", width="stretch"):
            try:
                api.post(f"/api/alerts/{sel_id}/status", json={"status": "acknowledged"})
                st.success(f"Alert {sel_id} acknowledged.")
                st.rerun()
            except ApiError as exc:
                st.error(str(exc))
        if b2.button("Resolve", key=f"al_res_{sel_id}", width="stretch"):
            try:
                api.post(f"/api/alerts/{sel_id}/status", json={"status": "resolved"})
                st.success(f"Alert {sel_id} resolved.")
                st.rerun()
            except ApiError as exc:
                st.error(str(exc))
        if b3.button("View Associated Video", key=f"al_vid_{sel_id}", disabled=vid is None, width="stretch"):
            navigate_to("Frame Explorer", video_id=vid, frame_id=None)
            st.rerun()
        if b4.button("Inspect Related Frame", key=f"al_frm_{sel_id}", disabled=not (vid and fids), width="stretch"):
            navigate_to("Frame Explorer", video_id=vid, frame_id=fids[0])
            st.rerun()

    with right:
        if fids:
            try:
                st.image(api.image(fids[0], annotated=True, max_width=480),
                         caption=f"Supporting frame: {fids[0]}", width="stretch")
            except ApiError:
                st.warning("Evidence frame unavailable")
