"""Reusable enterprise SOC UI components and SVG iconography."""
from __future__ import annotations

import html

import plotly.graph_objects as go
import streamlit as st

from dashboard.theme import PALETTE

_SVG_ICONS = {
    "brand": (
        '<svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="#28C5E8" '
        'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M12 2L4 5v6.09c0 5.05 3.41 9.76 8 10.91 4.59-1.15 8-5.86 8-10.91V5l-8-3z"/>'
        '<circle cx="12" cy="11" r="2.5" stroke="#3978F6"/>'
        '<path d="M7.5 11h2M14.5 11h2M12 6.5v2M12 13.5v2" stroke="#3978F6"/></svg>'
    ),
    "overview": (
        '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2"><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/>'
        '<rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/></svg>'
    ),
    "video": (
        '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2"><polygon points="5 3 19 12 5 21 5 3"/></svg>'
    ),
    "frames": (
        '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2"><rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/>'
        '<polyline points="21 15 16 10 5 21"/></svg>'
    ),
    "events": (
        '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2"><circle cx="12" cy="12" r="9"/><polyline points="12 7 12 12 15 15"/></svg>'
    ),
    "alerts": (
        '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/>'
        '<line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>'
    ),
    "telemetry": (
        '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2"><circle cx="12" cy="12" r="2"/><path d="M16.24 7.76a6 6 0 0 1 0 8.49m-8.48-.01a6 6 0 0 1 0-8.49"/>'
        '<path d="M19.07 4.93a10 10 0 0 1 0 14.14m-14.14 0a10 10 0 0 1 0-14.14"/></svg>'
    ),
    "shield": (
        '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>'
    ),
    "target": (
        '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="3"/></svg>'
    ),
    "check": (
        '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2"><polyline points="20 6 9 17 4 12"/></svg>'
    ),
}

_SOURCE_LABELS = {
    "telemetry_provided": ("Telemetry Provided", "success"),
    "configured_zone": ("Configured Zone", "blue"),
    "simulated": ("Simulated Zone", "warning"),
    "inferred": ("Inferred", "info"),
    "unknown": ("Unknown Source", "neutral"),
}

_SEVERITY_TONES = {
    "critical": "critical",
    "high": "critical",
    "medium": "warning",
    "low": "success",
}

_STATUS_TONES = {
    "completed": "success",
    "processing": "info",
    "pending": "neutral",
    "failed": "critical",
    "new": "warning",
    "acknowledged": "blue",
    "resolved": "success",
}

CHART_COLORS = [
    PALETTE["cyan"],
    PALETTE["blue"],
    PALETTE["info"],
    PALETTE["warning"],
    PALETTE["success"],
    PALETTE["secondary"],
]


def svg_icon(name: str) -> str:
    return _SVG_ICONS.get(name, _SVG_ICONS["shield"])


def badge(text: str, tone: str = "neutral") -> str:
    safe = html.escape(str(text))
    valid = {"blue", "cyan", "info", "success", "warning", "critical", "neutral"}
    cls = tone if tone in valid else "neutral"
    return f'<span class="soc-badge soc-badge-{cls}">{safe}</span>'


def pill(text: str, tone: str = "neutral") -> str:
    tone_map = {"accent": "blue", "indigo": "cyan"}
    return badge(text, tone_map.get(tone, tone))


def provenance_html(location: str | None, location_source: str | None = None) -> str:
    loc = location or "Unknown location"
    src_label, tone = _SOURCE_LABELS.get(location_source or "unknown", ("Unknown Source", "neutral"))
    return f"{badge(loc, 'neutral')} {badge(src_label, tone)}"


def severity_pill(severity: str) -> str:
    sev = (severity or "low").lower()
    return badge(sev.upper(), _SEVERITY_TONES.get(sev, "neutral"))


def status_pill(status: str) -> str:
    st_l = (status or "pending").lower()
    return badge(st_l.upper(), _STATUS_TONES.get(st_l, "neutral"))


def page_header(title: str, subtitle: str, badge_html: str = "", breadcrumb: str = "") -> None:
    bc_html = f'<div class="soc-breadcrumb">{html.escape(breadcrumb)}</div>' if breadcrumb else ""
    st.markdown(
        f"""
        <div class="soc-header">
          <div>
            {bc_html}
            <h1>{html.escape(title)}</h1>
            <div class="soc-subtitle">{html.escape(subtitle)}</div>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">{badge_html}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def section_header(title: str, subtitle: str = "", right_html: str = "") -> None:
    sub_html = f'<span class="soc-sec-sub">{html.escape(subtitle)}</span>' if subtitle else ""
    st.markdown(
        f"""
        <div class="soc-sec-hdr">
          <div><span class="soc-sec-title">{html.escape(title)}</span> &nbsp; {sub_html}</div>
          <div>{right_html}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def kpi_card(label: str, value: object, subtext: str = "", icon: str = "shield",
             accent: str | None = None) -> None:
    border_col = accent or PALETTE["blue"]
    icon_svg = svg_icon(icon) if icon in _SVG_ICONS else svg_icon("shield")
    st.markdown(
        f"""
        <div class="soc-kpi" style="border-top-color:{border_col};">
          <div class="soc-kpi-top">
            <span class="soc-kpi-label">{html.escape(label)}</span>
            <span style="color:{border_col};display:inline-flex;">{icon_svg}</span>
          </div>
          <div class="soc-kpi-val">{html.escape(str(value))}</div>
          <div class="soc-kpi-sub">{html.escape(subtext)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def empty_state(title: str, message: str) -> None:
    st.markdown(
        f"""
        <div class="soc-empty">
          <div style="font-weight:600;color:{PALETTE['text']};margin-bottom:4px;">{html.escape(title)}</div>
          <div style="font-size:0.84rem;color:{PALETTE['secondary']};">{html.escape(message)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def navigate_to(page: str, video_id: str | None = None, frame_id: str | None = None) -> None:
    """Queue a cross-page jump cleanly before sidebar radio renders."""
    st.session_state["nav_pending"] = page
    if video_id is not None:
        st.session_state["fx_video_id"] = video_id
        st.session_state["fx_offset"] = 0
    if frame_id is not None:
        st.session_state["fx_frame_id"] = frame_id


def style_figure(fig: go.Figure, height: int = 300) -> go.Figure:
    fig.update_layout(
        height=height,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(19,31,51,0.55)",
        font={"color": PALETTE["text"], "family": "Inter, sans-serif", "size": 12},
        margin={"l": 16, "r": 16, "t": 24, "b": 16},
        legend={"bgcolor": "rgba(0,0,0,0)", "font": {"color": PALETTE["secondary"], "size": 11}},
        xaxis={"gridcolor": PALETTE["border"], "zerolinecolor": PALETTE["border"],
               "tickfont": {"color": PALETTE["secondary"], "size": 11}},
        yaxis={"gridcolor": PALETTE["border"], "zerolinecolor": PALETTE["border"],
               "tickfont": {"color": PALETTE["secondary"], "size": 11}},
        hoverlabel={"bgcolor": PALETTE["elevated"], "bordercolor": PALETTE["border"],
                    "font": {"color": PALETTE["text"], "size": 12}},
    )
    return fig
