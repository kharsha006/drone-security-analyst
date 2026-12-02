"""Two-stage Frame Explorer: Stage A Video Library & Stage B Isolated Per-Video Explorer."""
from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from dashboard.api_client import ApiError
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
from dashboard.theme import PALETTE
from dashboard.timestamps import parse_timestamps

_PAGE_SIZE = 12


def _reset_stage_b_filters() -> None:
    st.session_state["fx_frame_id"] = None
    st.session_state["fx_offset"] = 0
    for key, default in (
        ("fx_obj", ""),
        ("fx_zone", ""),
        ("fx_start", ""),
        ("fx_end", ""),
        ("fx_conf", 0.0),
        ("fx_desc", ""),
        ("fx_evcat", ""),
        ("fx_sev", ""),
        ("fx_track", ""),
    ):
        st.session_state[key] = default


def _render_stage_a_library(api, videos: list[dict]) -> None:
    page_header(
        "Video Library",
        "Stage A — Select a processed video to launch an isolated frame, event, and telemetry investigation",
        badge_html=badge(f"{len(videos)} REGISTERED VIDEO(S)", "cyan"),
        breadcrumb="OPERATIONS / FRAME EXPLORER / VIDEO LIBRARY",
    )

    if not videos:
        empty_state("Video Library Empty", "Upload and process a video in Video Analysis to populate the library.")
        return

    # Library search, sort, status & date filters
    f1, f2, f3, f4, f5 = st.columns([2, 1.2, 1.2, 1.2, 0.8])
    q = f1.text_input("Search filename or Video ID", key="fx_lib_q", placeholder="e.g. VID3ca780b8 or patrol.mp4")
    sort_by = f2.selectbox("Sort by", ["Newest", "Oldest", "Longest duration", "Shortest duration"], key="fx_lib_sort")
    status_f = f3.selectbox("Status", ["All", "completed", "processing", "pending", "failed"], key="fx_lib_status")
    dates = sorted({(v.get("start_time") or "")[:10] for v in videos if v.get("start_time")})
    date_f = f4.selectbox("Recording date", ["All dates", *dates], key="fx_lib_date")
    if f5.button("Clear", key="fx_lib_clear", width="stretch"):
        st.session_state["fx_lib_q"] = ""
        st.session_state["fx_lib_sort"] = "Newest"
        st.session_state["fx_lib_status"] = "All"
        st.session_state["fx_lib_date"] = "All dates"
        st.rerun()

    filtered = list(videos)
    if q and q.strip():
        ql = q.strip().lower()
        filtered = [v for v in filtered if ql in v["filename"].lower() or ql in v["video_id"].lower()]
    if status_f != "All":
        filtered = [v for v in filtered if v["status"].lower() == status_f]
    if date_f != "All dates":
        filtered = [v for v in filtered if (v.get("start_time") or "").startswith(date_f)]

    if sort_by == "Newest":
        filtered.sort(key=lambda v: v.get("created_at") or v["start_time"], reverse=True)
    elif sort_by == "Oldest":
        filtered.sort(key=lambda v: v.get("created_at") or v["start_time"])
    elif sort_by == "Longest duration":
        filtered.sort(key=lambda v: v.get("duration_seconds", 0.0), reverse=True)
    else:
        filtered.sort(key=lambda v: v.get("duration_seconds", 0.0))

    if not filtered:
        empty_state("No Videos Match Filters", "Adjust or clear the Video Library search/filter controls above.")
        return

    cols = st.columns(3)
    for idx, v in enumerate(filtered):
        vid = v["video_id"]
        with cols[idx % 3], st.container(border=True):
            try:
                st.image(api.video_thumbnail(vid), width="stretch")
            except ApiError:
                st.markdown(
                    f'<div class="soc-empty" style="padding:28px 8px;">No thumbnail ({v["status"]})</div>',
                    unsafe_allow_html=True,
                )
            st.markdown(
                f"<div style='display:flex;justify-content:space-between;align-items:center;margin-top:8px;'>"
                f"<strong>{v['filename']}</strong> {status_pill(v['status'])}</div>",
                unsafe_allow_html=True,
            )
            st.markdown(
                f"<div class='mono' style='color:{PALETTE['secondary']};font-size:0.75rem;margin-top:3px;'>"
                f"{vid} · {v['duration_seconds']:.1f}s · {v['start_time']}</div>",
                unsafe_allow_html=True,
            )
            st.markdown(
                f"<div style='margin:6px 0;'>{provenance_html(v.get('configured_zone'), v.get('location_source'))}</div>",
                unsafe_allow_html=True,
            )
            st.markdown(
                f"<div class='mono' style='font-size:0.76rem;color:{PALETTE['secondary']};margin-bottom:8px;'>"
                f"Frames: <b>{v.get('frames_indexed', 0)}</b> · Detections: <b>{v.get('detections_count', 0)}</b><br>"
                f"Tracked Vehicles: <b>{v.get('unique_tracked_vehicles', 0)}</b> · "
                f"Events: <b>{v.get('events_count', 0)}</b> · Alerts: <b>{v.get('alerts_count', 0)}</b>"
                f"</div>",
                unsafe_allow_html=True,
            )
            if st.button("Open Explorer", key=f"open_vid_{vid}", type="primary", width="stretch"):
                _reset_stage_b_filters()
                st.session_state["fx_video_id"] = vid
                st.rerun()


def _render_frame_details(api, frame_id: str, expected_vid: str) -> None:
    try:
        details = api.get(f"/api/frames/{frame_id}/details")
    except ApiError as exc:
        st.error(f"Could not load frame details: {exc}")
        return

    fr = details["frame"]
    if fr["video_id"] != expected_vid:
        st.session_state["fx_frame_id"] = None
        return

    events = details.get("events", [])
    alerts = details.get("alerts", [])
    prev_id = details.get("prev_frame_id")
    next_id = details.get("next_frame_id")

    section_header(
        f"Frame Inspection · {fr['frame_id']}",
        f"Index {details.get('position', 0)} of {details.get('total_in_video', 0)} in {fr['video_id']}",
    )
    nav_1, nav_2, nav_3 = st.columns([1, 1, 1])
    if nav_1.button("← Previous Frame", disabled=prev_id is None, key="fx_prev_btn", width="stretch"):
        st.session_state["fx_frame_id"] = prev_id
        st.rerun()
    if nav_2.button("Next Frame →", disabled=next_id is None, key="fx_next_btn", width="stretch"):
        st.session_state["fx_frame_id"] = next_id
        st.rerun()
    if nav_3.button("Close Frame Inspector", key="fx_close_det", width="stretch"):
        st.session_state["fx_frame_id"] = None
        st.rerun()

    im1, im2 = st.columns(2)
    with im1:
        st.caption("Original Frame")
        try:
            st.image(api.image(frame_id, annotated=False), width="stretch")
        except ApiError:
            st.warning("Original image unavailable")
    with im2:
        st.caption("Annotated Frame (YOLOv8n Boxes, Confidence, Track IDs)")
        try:
            st.image(api.image(frame_id, annotated=True), width="stretch")
        except ApiError:
            st.warning("Annotated image unavailable")

    m_l, m_r = st.columns(2)
    with m_l:
        st.markdown("**Metadata & Visual Description**")
        st.markdown(provenance_html(fr.get("location"), fr.get("location_source")), unsafe_allow_html=True)
        st.markdown(
            f"<div class='mono' style='font-size:0.78rem;color:{PALETTE['secondary']};margin:6px 0;'>"
            f"Video ID: {fr['video_id']} · Frame #: {fr['frame_number']} · Timestamp: {fr['timestamp']}"
            f"</div>",
            unsafe_allow_html=True,
        )
        st.info(fr.get("caption") or f"No caption ({fr.get('caption_status')})")

        dets = fr.get("detections") or []
        st.markdown("**Detections & Bounding Boxes**")
        if dets:
            ddf = pd.DataFrame([{
                "Class": d["class_name"],
                "Confidence": round(d["confidence"], 3),
                "Track ID": d.get("track_id") or "untracked",
                "Event ID": d.get("event_id") or "—",
                "BBox (x1,y1,x2,y2)": ", ".join(f"{v:.0f}" for v in d["bbox"]),
            } for d in dets])
            st.dataframe(ddf, width="stretch", hide_index=True)
        else:
            st.caption("No object detections stored for this frame.")

    with m_r:
        st.markdown("**Associated Telemetry**")
        tel = fr.get("telemetry")
        if tel:
            st.json(tel)
        else:
            st.caption("No telemetry attached to this frame (`Unknown location`).")

        st.markdown("**Related Events (Scoped to Video)**")
        if events:
            for e in events:
                st.markdown(
                    f"<div class='soc-card'>{severity_pill(e.get('severity', 'low'))} "
                    f"<span class='mono'>{e['event_id']}</span> — {e['description']}</div>",
                    unsafe_allow_html=True,
                )
        else:
            st.caption("No events linked to this frame.")

        st.markdown("**Related Alerts**")
        if alerts:
            for a in alerts:
                st.markdown(
                    f"<div class='soc-card'>{severity_pill(a['severity'])} "
                    f"<strong>{a.get('title') or a['alert_type']}</strong> "
                    f"(<span class='mono'>{a['alert_id']}</span>): {a['description']}</div>",
                    unsafe_allow_html=True,
                )
        else:
            st.caption("No alerts linked to this frame.")


def _render_stage_b_video_explorer(api, videos: list[dict], vid: str) -> None:
    video = next((v for v in videos if v["video_id"] == vid), None)
    if video is None:
        st.session_state["fx_video_id"] = None
        st.rerun()
        return

    nav_l, _, nav_r = st.columns([1.4, 2.6, 2])
    if nav_l.button("← Back to Video Library", width="stretch"):
        _reset_stage_b_filters()
        st.session_state["fx_video_id"] = None
        st.rerun()
    vid_ids = [v["video_id"] for v in videos]
    chosen = nav_r.selectbox(
        "Switch video",
        vid_ids,
        index=vid_ids.index(vid),
        format_func=lambda x: next((f"{v['filename']} ({x})" for v in videos if v["video_id"] == x), x),
        label_visibility="collapsed",
    )
    if chosen != vid:
        _reset_stage_b_filters()
        st.session_state["fx_video_id"] = chosen
        st.rerun()

    page_header(
        f"{video['filename']} · {vid}",
        f"Stage B — Strictly isolated exploration · Recorded {video['start_time']} · Interval {video.get('processing_interval', 1.0)}s",
        badge_html=f"{status_pill(video['status'])} {provenance_html(video.get('configured_zone'), video.get('location_source'))}",
        breadcrumb=f"OPERATIONS / FRAME EXPLORER / {vid}",
    )

    if video["status"] == "failed":
        st.error(f"Processing failed: {video.get('error')}")
    elif video.get("error"):
        st.warning(video["error"])

    k = st.columns(6)
    with k[0]:
        kpi_card("Duration", f"{video['duration_seconds']:.1f}s", f"{video['fps']:.1f} fps", "events")
    with k[1]:
        kpi_card("Indexed Frames", video.get("frames_indexed", 0), "Scoped to this video", "frames", PALETTE["cyan"])
    with k[2]:
        kpi_card("Detections", video.get("detections_count", 0), "Per-frame boxes", "target", PALETTE["info"])
    with k[3]:
        kpi_card("Tracked Vehicles", video.get("unique_tracked_vehicles", 0), "ByteTrack IDs", "shield", PALETTE["cyan"])
    with k[4]:
        kpi_card("Events", video.get("events_count", 0), "Video events", "events", PALETTE["blue"])
    with k[5]:
        kpi_card("Alerts", video.get("alerts_count", 0), "Rule alerts", "alerts",
                 PALETTE["critical"] if video.get("alerts_count", 0) else PALETTE["success"])

    # Video Preview & Interactive Timeline
    with st.expander("Video Preview & Timeline (Frames · Events · Alerts)", expanded=False):
        p_col, t_col = st.columns([1, 2])
        with p_col:
            try:
                st.video(api.video_bytes(vid))
            except ApiError:
                st.caption("Video file preview unavailable.")
        with t_col:
            tl_frames = api.get("/api/frames", video_id=vid, limit=300)
            tl_events = api.get("/api/events", video_id=vid, limit=200)
            tl_alerts = api.get("/api/alerts", video_id=vid, limit=200)
            if tl_frames:
                rows = [{
                    "timestamp": f["timestamp"], "kind": "Frame",
                    "label": f["frame_id"], "size": max(2, len(f.get("detected_objects") or [])),
                } for f in tl_frames]
                for e in tl_events:
                    rows.append({"timestamp": e["start_time"], "kind": "Event",
                                 "label": f"{e['event_id']} ({e['object_category']})", "size": max(4, e["observation_count"])})
                for a in tl_alerts:
                    rows.append({"timestamp": a["timestamp"], "kind": "Alert",
                                 "label": f"{a['alert_id']} ({a['severity']})", "size": 10})
                tdf = pd.DataFrame(rows)
                tdf["ts"] = parse_timestamps(tdf["timestamp"])
                tdf = tdf.dropna(subset=["ts"])
                if not tdf.empty:
                    fig = px.scatter(
                        tdf, x="ts", y="kind", color="kind", size="size", hover_data=["label"],
                        color_discrete_map={"Frame": CHART_COLORS[0], "Event": PALETTE["warning"], "Alert": PALETTE["critical"]},
                    )
                    fig.update_layout(xaxis_title="Timestamp (Asia/Kolkata)", yaxis_title="")
                    st.plotly_chart(style_figure(fig, height=230), width="stretch")
                j_id = st.selectbox("Jump to indexed frame", [f["frame_id"] for f in tl_frames], key="fx_jump")
                if st.button("Inspect Timeline Frame", key="fx_jump_btn"):
                    st.session_state["fx_frame_id"] = j_id
                    st.rerun()
            else:
                st.caption("No frames indexed for this video yet.")

    # Filters (strictly scoped to vid)
    with st.expander("Frame Filters (Scoped Strictly to Selected Video)", expanded=True):
        r1 = st.columns(4)
        obj = r1[0].selectbox("Object class", ["", "person", "car", "truck", "bus", "motorcycle", "bicycle"], key="fx_obj")
        zone = r1[1].text_input("Location / zone", key="fx_zone")
        start = r1[2].text_input("Start ISO timestamp", key="fx_start")
        end = r1[3].text_input("End ISO timestamp", key="fx_end")

        r2 = st.columns(5)
        min_conf = r2[0].slider("Min confidence", 0.0, 1.0, 0.0, 0.05, key="fx_conf")
        desc = r2[1].text_input("Description keyword", key="fx_desc")
        ev_cat = r2[2].selectbox("Event type", ["", "person_detection", "vehicle_observation",
                                                "loitering", "unusual_activity", "object_activity"], key="fx_evcat")
        sev_f = r2[3].selectbox("Alert severity", ["", "critical", "high", "medium", "low"], key="fx_sev")
        track_id = r2[4].text_input("Tracking ID", key="fx_track")

        b1, b2, b3 = st.columns([1, 1, 2])
        if b1.button("Apply Filters", type="primary", width="stretch"):
            st.session_state["fx_offset"] = 0
            st.session_state["fx_frame_id"] = None
        if b2.button("Clear Filters", width="stretch"):
            _reset_stage_b_filters()
            st.rerun()
        view_mode = b3.radio("Gallery imagery", ["Annotated", "Original"], horizontal=True, label_visibility="collapsed")
        show_annotated = view_mode == "Annotated"

    offset = int(st.session_state.get("fx_offset", 0))
    try:
        res = api.get(
            f"/api/videos/{vid}/frames",
            object_class=obj or None,
            location=zone or None,
            start=start or None,
            end=end or None,
            min_confidence=min_conf if min_conf > 0 else None,
            description=desc or None,
            event_category=ev_cat or None,
            alert_severity=sev_f or None,
            track_id=track_id or None,
            offset=offset,
            limit=_PAGE_SIZE,
        )
    except ApiError as exc:
        st.error(str(exc))
        return

    total = res.get("total", 0)
    frames = res.get("items", [])

    if st.session_state.get("fx_frame_id"):
        _render_frame_details(api, st.session_state["fx_frame_id"], vid)

    pg_l, pg_m, pg_r = st.columns([3, 1, 1])
    start_idx = offset + 1 if total else 0
    end_idx = min(offset + len(frames), total)
    with pg_l:
        section_header("Frame Gallery", f"Showing {start_idx}–{end_idx} of {total} frames in {vid}")
    if pg_m.button("← Prev Page", disabled=offset <= 0, width="stretch"):
        st.session_state["fx_offset"] = max(0, offset - _PAGE_SIZE)
        st.rerun()
    if pg_r.button("Next Page →", disabled=(offset + _PAGE_SIZE >= total), width="stretch"):
        st.session_state["fx_offset"] = offset + _PAGE_SIZE
        st.rerun()

    if not frames:
        empty_state("No Frames Match Filters", f"No frames in {vid} match the current filter criteria.")
        return

    gcols = st.columns(3)
    for i, f in enumerate(frames):
        with gcols[i % 3], st.container(border=True):
            try:
                st.image(api.image(f["frame_id"], annotated=show_annotated, max_width=480), width="stretch")
            except ApiError:
                st.warning("Image unavailable")
            st.markdown(f"<span class='mono'><strong>{f['frame_id']}</strong></span> · Frame #{f['frame_number']}",
                        unsafe_allow_html=True)
            st.markdown(f"<div class='mono' style='font-size:0.75rem;color:{PALETTE['secondary']};'>{f['timestamp']}</div>",
                        unsafe_allow_html=True)
            st.markdown(provenance_html(f.get("location"), f.get("location_source")), unsafe_allow_html=True)

            objs = f.get("detected_objects") or []
            confs = f.get("confidence_scores") or []
            tids = f.get("track_ids") or [None] * len(objs)
            det_str = ", ".join(
                f"{o}{(' #' + tid) if tid else ''} ({c:.2f})"
                for o, c, tid in zip(objs, confs, tids)
            )
            st.caption("Detections: " + (det_str[:110] + ("…" if len(det_str) > 110 else "") or "none"))
            st.write(f.get("caption") or f"No caption ({f.get('caption_status')})")
            if st.button("Inspect Frame", key=f"insp_{f['frame_id']}", width="stretch"):
                st.session_state["fx_frame_id"] = f["frame_id"]
                st.rerun()


def render(api):
    st.session_state.setdefault("fx_video_id", None)
    st.session_state.setdefault("fx_frame_id", None)
    st.session_state.setdefault("fx_offset", 0)

    videos = api.get("/api/videos")
    selected_vid = st.session_state.get("fx_video_id")
    if not selected_vid:
        _render_stage_a_library(api, videos)
    else:
        _render_stage_b_video_explorer(api, videos, selected_vid)
