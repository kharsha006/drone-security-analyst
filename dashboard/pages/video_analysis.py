"""Video Ingestion Workspace: drag-and-drop upload, CV configuration, zones, and structured summaries."""
from __future__ import annotations

import time
from datetime import datetime

import pandas as pd
import streamlit as st

from dashboard.api_client import ApiError
from dashboard.components import (
    badge,
    empty_state,
    kpi_card,
    page_header,
    provenance_html,
    section_header,
    status_pill,
)
from dashboard.theme import PALETTE

_UNASSIGNED = "Unknown / Unassigned (no location claim)"
_SIM_PATROL = "Simulated Patrol (cycle configured zones)"


def render(api):
    page_header(
        "Video Ingestion & Analysis",
        "Upload aerial or surveillance video, configure YOLOv8n + ByteTrack + BLIP, and inspect structured summaries",
        badge_html=badge("MAX 500 MB", "info") + " " + badge("MP4 · AVI · MOV · MKV", "cyan"),
        breadcrumb="OPERATIONS / VIDEO ANALYSIS",
    )

    zones = api.get("/api/zones")
    zone_names = [z["name"] for z in zones] if zones else ["Main Gate", "Parking Area", "Perimeter Fence"]
    zone_options = [_UNASSIGNED, _SIM_PATROL, *zone_names]

    left, right = st.columns([3, 2])
    with left:
        section_header("Ingestion & Pipeline Controls", "Configure timestamps, CV thresholds, and provenance")
        with st.container(border=True):
            up = st.file_uploader(
                "Drag and drop video file (MP4, AVI, MOV, MKV — up to 500 MB)",
                type=["mp4", "avi", "mov", "mkv"],
            )
            if up is not None:
                st.video(up)

            c1, c2, c3 = st.columns(3)
            d = c1.date_input("Recording date", datetime.now().date())
            t = c2.time_input("Recording start time", datetime.now().time().replace(microsecond=0))
            interval = c3.number_input("Extraction interval (s)", 0.1, 60.0, 1.0, 0.1)

            c4, c5, c6 = st.columns([2, 1, 1])
            zone_choice = c4.selectbox("Monitoring zone", zone_options)
            min_conf = c5.slider("Confidence threshold", 0.10, 0.90, 0.35, 0.05)
            enable_tracking = c6.checkbox("Enable ByteTrack", value=True)

            if zone_choice == _UNASSIGNED:
                st.info("Location provenance: `Unknown / Unassigned` — recommended for unmapped or highway footage.")
            elif zone_choice == _SIM_PATROL:
                st.warning("Location provenance: `Simulated` — simulator cycles zones; not real drone GPS.")
            else:
                st.caption(f"Location provenance: `Configured Zone` (**{zone_choice}**) with simulated coordinate anchor.")

            if st.button("Upload & Start Analysis", type="primary", disabled=up is None, width="stretch"):
                t_start = time.perf_counter()
                try:
                    with st.spinner("Uploading video and queuing YOLOv8n + ByteTrack + BLIP pipeline..."):
                        v = api.post(
                            "/api/videos/upload",
                            files={"file": (up.name, up.getvalue())},
                            data={"recording_start": datetime.combine(d, t).isoformat()},
                        )
                        if zone_choice == _UNASSIGNED:
                            loc_arg, sim_tel = "Unknown / Unassigned", False
                        elif zone_choice == _SIM_PATROL:
                            loc_arg, sim_tel = None, True
                        else:
                            loc_arg, sim_tel = zone_choice, True
                        api.post(
                            f"/api/videos/{v['video_id']}/process",
                            json={
                                "interval_seconds": interval,
                                "location": loc_arg,
                                "simulate_telemetry": sim_tel,
                                "min_confidence": min_conf,
                                "enable_tracking": enable_tracking,
                            },
                        )
                    elapsed = time.perf_counter() - t_start
                    st.session_state["last_ingest_sec"] = round(elapsed, 2)
                    st.success(f"Queued `{v['video_id']}` ({up.name}) in {elapsed:.2f}s. Click Refresh Status below.")
                except ApiError as exc:
                    st.error(f"Ingestion failed: {exc}")

    with right:
        section_header("Monitoring Zones", "Configurable site labels (not verified GPS)")
        with st.container(border=True):
            if zones:
                zdf = pd.DataFrame(zones)[["name", "restricted", "latitude", "longitude", "source"]]
                st.dataframe(zdf, width="stretch", hide_index=True)
            with st.form("add_zone_form", clear_on_submit=True):
                st.markdown("**Add or Update Zone**")
                zn = st.text_input("Zone name")
                zd = st.text_input("Description")
                zc1, zc2, zc3 = st.columns(3)
                zlat = zc1.number_input("Latitude", value=17.3850, format="%.6f")
                zlon = zc2.number_input("Longitude", value=78.4860, format="%.6f")
                zres = zc3.checkbox("Restricted")
                if st.form_submit_button("Save Monitoring Zone", width="stretch"):
                    try:
                        api.post("/api/zones", json={
                            "name": zn, "description": zd or None,
                            "latitude": zlat, "longitude": zlon, "restricted": zres,
                        })
                        st.success(f"Saved zone '{zn}'.")
                        st.rerun()
                    except ApiError as exc:
                        st.error(str(exc))

    h_l, h_r = st.columns([4, 1])
    with h_l:
        section_header("Ingestion Registry & Analysis Results", "Inspect processing status and structured summaries")
    if h_r.button("Refresh Status", width="stretch"):
        st.rerun()

    videos = api.get("/api/videos")
    if not videos:
        empty_state("No Videos Registered", "Upload a video above to populate the ingestion registry.")
        return

    vdf = pd.DataFrame(videos)
    cols_show = [c for c in [
        "video_id", "filename", "status", "duration_seconds", "frames_indexed",
        "detections_count", "unique_tracked_vehicles", "events_count", "alerts_count",
        "location_source", "start_time"
    ] if c in vdf.columns]
    st.dataframe(vdf[cols_show], width="stretch", hide_index=True)

    vid = st.selectbox("Select video to inspect post-processing summary", [v["video_id"] for v in videos])
    sel = next(v for v in videos if v["video_id"] == vid)
    st.markdown(
        f"<div class='soc-card'><strong>{sel['filename']}</strong> "
        f"<span class='mono' style='color:{PALETTE['secondary']};'>({sel['video_id']})</span> &nbsp; "
        f"{status_pill(sel['status'])} &nbsp; {provenance_html(sel.get('configured_zone'), sel.get('location_source'))}</div>",
        unsafe_allow_html=True,
    )

    if sel["status"] == "failed":
        st.error(f"Processing failed: {sel.get('error')}")
    elif sel.get("error"):
        st.warning(sel["error"])

    if sel["status"] == "completed":
        s = api.get(f"/api/videos/{vid}/summary")
        k = st.columns(6)
        with k[0]:
            kpi_card("Duration", f"{s.get('duration_seconds', sel['duration_seconds']):.1f}s",
                     f"{sel['fps']:.1f} fps", "events")
        with k[1]:
            kpi_card("Indexed Frames", s.get("frames", 0),
                     f"Interval {sel.get('processing_interval', 1.0)}s", "frames", PALETTE["cyan"])
        with k[2]:
            objs = s.get("objects_detected") or {}
            kpi_card("Detections", sum(objs.values()), f"{len(objs)} class(es)", "target", PALETTE["info"])
        with k[3]:
            kpi_card("Tracked Objects", s.get("unique_track_count", 0),
                     f"{s.get('vehicle_observations', 0)} vehicle obs.", "shield", PALETTE["cyan"])
        with k[4]:
            kpi_card("Events", s.get("events", 0), "Grouped activity", "events", PALETTE["blue"])
        with k[5]:
            kpi_card("Alerts", s.get("alerts", 0), "Rule triggers", "alerts",
                     PALETTE["critical"] if s.get("alerts", 0) else PALETTE["success"])

        if st.session_state.get("last_ingest_sec"):
            st.caption(f"Last upload/dispatch latency: {st.session_state['last_ingest_sec']}s")

        st.markdown("#### Structured Activity Summary")
        st.info(s["summary"])

        frames = api.get("/api/frames", video_id=vid, limit=9)
        if frames:
            st.markdown("#### Annotated Evidence Preview")
            cols = st.columns(3)
            for i, f in enumerate(frames):
                with cols[i % 3], st.container(border=True):
                    try:
                        st.image(api.image(f["frame_id"], annotated=True, max_width=480), width="stretch")
                    except ApiError:
                        st.warning("Image unavailable")
                    st.markdown(f"<span class='mono'>{f['frame_id']}</span> · <span class='mono'>{f['timestamp']}</span>",
                                unsafe_allow_html=True)
                    st.caption(f["caption"] or f"No caption ({f['caption_status']})")
