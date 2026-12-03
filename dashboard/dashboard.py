"""Global Streamlit SOC shell, navigation sidebar, and health indicators."""
from __future__ import annotations

import os

import streamlit as st

try:  # python-dotenv is optional (Render injects env vars directly; local dev uses .env)
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:  # pragma: no cover
    pass

from dashboard import theme
from dashboard.api_client import ApiClient, ApiError
from dashboard.components import svg_icon
from dashboard.pages import (
    alerts,
    assistant,
    event_history,
    frame_explorer,
    overview,
    telemetry,
    video_analysis,
)
from dashboard.theme import PALETTE

PAGES = {
    "Overview": overview,
    "Video Analysis": video_analysis,
    "Frame Explorer": frame_explorer,
    "Event History": event_history,
    "Security Alerts": alerts,
    "Telemetry": telemetry,
    "AI Security Assistant": assistant,
}

_NAV_LABELS = {
    "Overview": "Overview  ·  Command Center",
    "Video Analysis": "Video Analysis  ·  Ingestion",
    "Frame Explorer": "Frame Explorer  ·  Library",
    "Event History": "Event History  ·  Activity",
    "Security Alerts": "Security Alerts  ·  Triage",
    "Telemetry": "Telemetry  ·  Drone Feed",
    "AI Security Assistant": "AI Security Assistant  ·  Copilot",
}


def _health_dot(color: str) -> str:
    return f'<span class="soc-dot" style="background:{color};"></span>'


def _resolve_api_url() -> str:
    raw = (os.getenv("API_URL") or "").strip().rstrip("/")
    if not raw:
        return "http://127.0.0.1:8000"
    if "://" not in raw:
        scheme = "http" if raw.startswith(("127.", "localhost")) else "https"
        raw = f"{scheme}://{raw}"
    return raw


def run() -> None:
    st.set_page_config(
        page_title="Drone Security Analyst · Aerial Intelligence",
        page_icon="🛡️",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    theme.inject()
    api = ApiClient(_resolve_api_url())

    if "nav_pending" in st.session_state:
        st.session_state["nav_radio"] = st.session_state.pop("nav_pending")

    with st.sidebar:
        st.markdown(
            f"""
            <div class="soc-brand">
              <div>{svg_icon("brand")}</div>
              <div>
                <div class="soc-brand-title">DRONE SECURITY ANALYST</div>
                <div class="soc-brand-sub">AERIAL INTELLIGENCE</div>
              </div>
            </div>
            <div class="soc-nav-group">Navigation</div>
            """,
            unsafe_allow_html=True,
        )
        page = st.radio(
            "Navigation",
            list(PAGES),
            key="nav_radio",
            format_func=lambda name: _NAV_LABELS.get(name, name),
            label_visibility="collapsed",
        )

    try:
        health = api.get("/api/health")
        api_ok = health.get("status") == "ok"
        db_ok = health.get("database") == "ok"
        llm_on = bool(health.get("llm_configured"))

        with st.sidebar:
            st.markdown(
                f"""
                <div class="soc-health-box">
                  <div class="soc-nav-group" style="margin-top:0;">System Health</div>
                  <div class="soc-health-row">
                    <span>{_health_dot(PALETTE['success'] if api_ok else PALETTE['warning'])}FastAPI Service</span>
                    <span class="mono">{health.get('status', 'unknown').upper()}</span>
                  </div>
                  <div class="soc-health-row">
                    <span>{_health_dot(PALETTE['success'] if db_ok else PALETTE['critical'])}SQLite Index</span>
                    <span class="mono">{health.get('database', 'unknown').upper()}</span>
                  </div>
                  <div class="soc-health-row">
                    <span>{_health_dot(PALETTE['info'] if llm_on else PALETTE['muted'])}Assistant Mode</span>
                    <span class="mono">{'LLM' if llm_on else 'FALLBACK'}</span>
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        PAGES[page].render(api)
    except ApiError as exc:
        st.error(
            f"Backend service unavailable at `{api.http.base_url}`. "
            f"Ensure the FastAPI service is running (locally: `uvicorn main:app --host 127.0.0.1 --port 8000`, "
            f"or verify `API_URL` in Render environment settings).\n\n{exc}"
        )
