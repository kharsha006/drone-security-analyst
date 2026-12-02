"""Modern SOC AI Security Assistant workspace with structured evidence cards."""
from __future__ import annotations

import streamlit as st

from dashboard.api_client import ApiError
from dashboard.components import (
    badge,
    navigate_to,
    page_header,
    severity_pill,
    status_pill,
)
from dashboard.theme import PALETTE

_SUGGESTIONS = [
    "How many vehicles were detected?",
    "Show me all high-severity alerts",
    "Were any people detected near restricted areas?",
    "Summarize the latest monitoring session",
    "Which video contains the most vehicle activity?",
    "How many unique tracked vehicles were observed?",
]


def _send_query(api, q: str, ref) -> None:
    ss = st.session_state
    ss["chat"].append({"role": "user", "content": q})
    try:
        with st.spinner("Querying indexed database tools..."):
            r = api.post(
                "/api/agent/chat",
                json={
                    "message": q,
                    "conversation_id": ss["conversation_id"],
                    "reference_date": ref.isoformat() if ref else None,
                },
            )
        ss["conversation_id"] = r["conversation_id"]
        ss["chat"].append({
            "role": "assistant",
            "content": r["answer"],
            "meta": {"mode": r["mode"], "evidence": r["evidence"], "tool_calls": r.get("tool_calls", [])},
        })
    except ApiError as exc:
        ss["chat"].append({"role": "assistant", "content": f"Request failed: {exc}"})


def _render_evidence_cards(api, ev: dict, msg_idx: int) -> None:
    fids = ev.get("frame_ids") or []
    eids = ev.get("event_ids") or []
    aids = ev.get("alert_ids") or []
    if not (fids or eids or aids):
        return

    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown("**Cited Events**")
        if eids:
            for eid in eids[:4]:
                st.markdown(f"<div class='soc-card'><span class='mono'>{eid}</span></div>", unsafe_allow_html=True)
        else:
            st.caption("None cited")
    with c2:
        st.markdown("**Cited Alerts**")
        if aids:
            for aid in aids[:4]:
                st.markdown(f"<div class='soc-card'>{severity_pill('high')} <span class='mono'>{aid}</span></div>",
                            unsafe_allow_html=True)
        else:
            st.caption("None cited")
    with c3:
        st.markdown("**Cited Frames**")
        if fids:
            for fid in fids[:3]:
                vid = fid.split("_F", 1)[0] if "_F" in fid else None
                st.markdown(f"<div class='soc-card'><span class='mono'>{fid}</span></div>", unsafe_allow_html=True)
                if vid and st.button(f"Inspect {fid}", key=f"chat_jmp_{msg_idx}_{fid}", width="stretch"):
                    navigate_to("Frame Explorer", video_id=vid, frame_id=fid)
                    st.rerun()
        else:
            st.caption("None cited")


def render(api):
    health = api.get("/api/health")
    llm_on = bool(health.get("llm_configured"))
    mode_badge = badge("LIVE LLM MODE", "success") if llm_on else badge("OFFLINE DATABASE FALLBACK", "warning")

    page_header(
        "AI Security Assistant",
        "Ask natural-language questions grounded strictly in indexed videos, frames, events, alerts, and telemetry",
        badge_html=mode_badge,
        breadcrumb="INTELLIGENCE / AI ASSISTANT",
    )

    if not llm_on:
        st.info(
            "Operating in **Offline Database Fallback Mode** (`LLM_PROVIDER=none`). "
            "Questions are answered deterministically via validated database tools without an external LLM."
        )

    ref = st.sidebar.date_input(
        "'Today' means",
        value=None,
        help="Reference date for relative queries like 'today' or 'yesterday'",
    )
    ss = st.session_state
    ss.setdefault("chat", [])
    ss.setdefault("conversation_id", None)

    if st.sidebar.button("Reset Conversation", width="stretch"):
        ss["chat"], ss["conversation_id"] = [], None
        st.rerun()

    st.caption("Suggested intelligence queries:")
    scols = st.columns(3)
    for idx, prompt in enumerate(_SUGGESTIONS):
        if scols[idx % 3].button(prompt, key=f"sugg_{idx}", width="stretch"):
            _send_query(api, prompt, ref)
            st.rerun()

    st.markdown("---")
    if not ss["chat"]:
        st.markdown(
            f"<div class='soc-card' style='color:{PALETTE['secondary']};'>"
            f"Ask a question below or select a suggested query. Every factual claim cites stored IDs and timestamps "
            f"and clearly states when data is unavailable.</div>",
            unsafe_allow_html=True,
        )

    for idx, m in enumerate(ss["chat"]):
        with st.chat_message(m["role"]):
            st.markdown(m["content"])
            if m.get("meta"):
                ev = m["meta"].get("evidence", {})
                tools = [t["name"] for t in m["meta"].get("tool_calls", [])]
                mode_lbl = m["meta"].get("mode", "fallback")
                with st.expander("Evidence & Tool Trace"):
                    st.markdown(
                        f"{status_pill('completed')} &nbsp; Mode: `{mode_lbl}` · "
                        f"Tools: `{', '.join(tools) or 'none'}`",
                        unsafe_allow_html=True,
                    )
                    _render_evidence_cards(api, ev, idx)
                    st.json(ev)

    with st.form("assistant_input_form", clear_on_submit=True):
        in_col, btn_col = st.columns([5, 1])
        q = in_col.text_input(
            "Query",
            placeholder="Ask about detected vehicles, tracked IDs, alerts, telemetry, or video summaries...",
            label_visibility="collapsed",
        )
        submitted = btn_col.form_submit_button("Send", type="primary", width="stretch")
    if submitted and q and q.strip():
        _send_query(api, q.strip(), ref)
        st.rerun()
