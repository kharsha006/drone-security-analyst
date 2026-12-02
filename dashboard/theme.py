"""Centralized SOC / IBM Carbon-inspired design tokens and CSS for Drone Security Analyst."""
from __future__ import annotations

import streamlit as st

PALETTE = {
    "bg": "#080E1A",
    "sidebar": "#0D1728",
    "card": "#131F33",
    "elevated": "#1A2940",
    "blue": "#3978F6",
    "cyan": "#28C5E8",
    "text": "#F1F5FC",
    "secondary": "#9AAAC0",
    "muted": "#718198",
    "border": "#25344B",
    "success": "#22C55E",
    "warning": "#F5A623",
    "critical": "#F04452",
    "info": "#38BDF8",
}

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=Inter:wght@400;500;600;700&family=Space+Grotesk:wght@500;600;700&display=swap');

:root {
  --bg-main: #080E1A;
  --bg-sidebar: #0D1728;
  --bg-card: #131F33;
  --bg-elevated: #1A2940;
  --blue: #3978F6;
  --cyan: #28C5E8;
  --text-primary: #F1F5FC;
  --text-secondary: #9AAAC0;
  --text-muted: #718198;
  --border: #25344B;
  --success: #22C55E;
  --warning: #F5A623;
  --critical: #F04452;
  --info: #38BDF8;
  --radius-sm: 6px;
  --radius-md: 8px;
}

html, body, [data-testid="stAppViewContainer"], .stApp {
  background-color: var(--bg-main) !important;
  color: var(--text-primary) !important;
  font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif !important;
}

[data-testid="stSidebar"] {
  background-color: var(--bg-sidebar) !important;
  border-right: 1px solid var(--border) !important;
}

[data-testid="stSidebar"] > div:first-child {
  padding-top: 16px !important;
}

.block-container {
  padding: 24px 32px 40px 32px !important;
  max-width: 1480px !important;
}

h1 {
  font-family: 'Space Grotesk', 'Inter', sans-serif !important;
  font-size: 1.55rem !important;
  font-weight: 600 !important;
  letter-spacing: -0.02em !important;
  color: var(--text-primary) !important;
  margin: 0 0 4px 0 !important;
}
h2 {
  font-family: 'Space Grotesk', 'Inter', sans-serif !important;
  font-size: 1.12rem !important;
  font-weight: 600 !important;
  letter-spacing: -0.01em !important;
  color: var(--text-primary) !important;
  margin: 8px 0 8px 0 !important;
}
h3 {
  font-family: 'Inter', sans-serif !important;
  font-size: 0.96rem !important;
  font-weight: 600 !important;
  color: var(--text-primary) !important;
}
p, li, label {
  color: var(--text-secondary);
}

.mono {
  font-family: 'IBM Plex Mono', ui-monospace, SFMono-Regular, Menlo, monospace !important;
  font-size: 0.82em;
}

/* Sidebar branding & navigation */
.soc-brand {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px;
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  margin-bottom: 16px;
}
.soc-brand-title {
  font-family: 'Space Grotesk', 'Inter', sans-serif;
  font-size: 0.86rem;
  font-weight: 700;
  letter-spacing: 0.04em;
  color: var(--text-primary);
  line-height: 1.2;
}
.soc-brand-sub {
  font-family: 'IBM Plex Mono', monospace;
  font-size: 0.68rem;
  letter-spacing: 0.08em;
  color: var(--cyan);
  margin-top: 2px;
}
.soc-nav-group {
  font-family: 'IBM Plex Mono', monospace;
  font-size: 0.68rem;
  font-weight: 600;
  letter-spacing: 0.08em;
  color: var(--text-muted);
  text-transform: uppercase;
  margin: 8px 0 6px 4px;
}

[data-testid="stSidebar"] [data-testid="stRadio"] > div[role="radiogroup"] {
  gap: 4px !important;
}
[data-testid="stSidebar"] [data-testid="stRadio"] label {
  background: transparent;
  border: 1px solid transparent;
  border-left: 3px solid transparent;
  border-radius: var(--radius-sm);
  padding: 8px 10px !important;
  margin: 0 !important;
  transition: background-color 0.15s ease, border-color 0.15s ease;
}
[data-testid="stSidebar"] [data-testid="stRadio"] label p {
  color: var(--text-secondary) !important;
  font-size: 0.875rem !important;
  font-weight: 500 !important;
}
[data-testid="stSidebar"] [data-testid="stRadio"] label:hover {
  background: var(--bg-card);
  border-color: var(--border);
}
[data-testid="stSidebar"] [data-testid="stRadio"] label[data-checked="true"],
[data-testid="stSidebar"] [data-testid="stRadio"] label:has(input:checked) {
  background: var(--bg-elevated) !important;
  border-color: var(--border) !important;
  border-left: 3px solid var(--blue) !important;
}
[data-testid="stSidebar"] [data-testid="stRadio"] label:has(input:checked) p {
  color: var(--text-primary) !important;
  font-weight: 600 !important;
}
[data-testid="stSidebar"] [data-testid="stRadio"] label > div:first-child {
  display: none !important;
}

.soc-health-box {
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 12px;
  margin-top: 8px;
}
.soc-health-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 0.78rem;
  color: var(--text-secondary);
  padding: 3px 0;
}
.soc-dot {
  display: inline-block;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  margin-right: 6px;
}

/* Page & section headers */
.soc-header {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-end;
  gap: 16px;
  padding-bottom: 16px;
  margin-bottom: 20px;
  border-bottom: 1px solid var(--border);
}
.soc-breadcrumb {
  font-family: 'IBM Plex Mono', monospace;
  font-size: 0.70rem;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--text-muted);
  margin-bottom: 4px;
}
.soc-subtitle {
  font-size: 0.88rem;
  color: var(--text-secondary);
  margin-top: 2px;
}
.soc-sec-hdr {
  display: flex;
  justify-content: space-between;
  align-items: center;
  border-bottom: 1px solid var(--border);
  padding-bottom: 8px;
  margin: 16px 0 12px 0;
}
.soc-sec-title {
  font-family: 'Space Grotesk', 'Inter', sans-serif;
  font-size: 0.98rem;
  font-weight: 600;
  color: var(--text-primary);
}
.soc-sec-sub {
  font-size: 0.78rem;
  color: var(--text-muted);
}

/* KPI & content cards */
.soc-kpi {
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-top: 2px solid var(--blue);
  border-radius: var(--radius-md);
  padding: 14px 16px;
  min-height: 104px;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}
.soc-kpi:hover {
  border-color: var(--blue);
  background: var(--bg-elevated);
}
.soc-kpi-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 8px;
}
.soc-kpi-label {
  font-size: 0.72rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--text-secondary);
}
.soc-kpi-val {
  font-family: 'Space Grotesk', 'Inter', sans-serif;
  font-size: 1.55rem;
  font-weight: 700;
  color: var(--text-primary);
  line-height: 1.1;
}
.soc-kpi-sub {
  font-size: 0.74rem;
  color: var(--text-muted);
  margin-top: 6px;
}

.soc-card {
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 14px 16px;
  margin-bottom: 8px;
  transition: border-color 0.15s ease;
}
.soc-card:hover {
  border-color: #364B6B;
}

/* Badges */
.soc-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 8px;
  border-radius: 4px;
  font-family: 'IBM Plex Mono', monospace;
  font-size: 0.70rem;
  font-weight: 600;
  letter-spacing: 0.02em;
  border: 1px solid var(--border);
  background: var(--bg-elevated);
  color: var(--text-secondary);
}
.soc-badge-blue { background: rgba(57,120,246,0.14); color: #93B4FA; border-color: rgba(57,120,246,0.40); }
.soc-badge-cyan { background: rgba(40,197,232,0.12); color: #67D9F2; border-color: rgba(40,197,232,0.36); }
.soc-badge-info { background: rgba(56,189,248,0.12); color: #7DD3FC; border-color: rgba(56,189,248,0.36); }
.soc-badge-success { background: rgba(34,197,94,0.12); color: #6EE79D; border-color: rgba(34,197,94,0.36); }
.soc-badge-warning { background: rgba(245,166,35,0.14); color: #F9C66B; border-color: rgba(245,166,35,0.42); }
.soc-badge-critical { background: rgba(240,68,82,0.15); color: #F78B94; border-color: rgba(240,68,82,0.45); }
.soc-badge-neutral { background: rgba(113,129,152,0.14); color: var(--text-secondary); border-color: var(--border); }

.badge-sim {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  background: rgba(245,166,35,0.12);
  color: #F9C66B;
  border: 1px solid rgba(245,166,35,0.45);
  padding: 6px 12px;
  border-radius: var(--radius-sm);
  font-family: 'IBM Plex Mono', monospace;
  font-size: 0.74rem;
  font-weight: 600;
  margin-bottom: 12px;
}

.soc-empty {
  background: var(--bg-card);
  border: 1px dashed var(--border);
  border-radius: var(--radius-md);
  padding: 24px 16px;
  text-align: center;
  color: var(--text-muted);
}

/* Native Streamlit widgets refinement */
.stButton > button {
  border-radius: var(--radius-sm) !important;
  border: 1px solid var(--border) !important;
  background-color: var(--bg-elevated) !important;
  color: var(--text-primary) !important;
  font-size: 0.84rem !important;
  font-weight: 500 !important;
  padding: 0.45rem 0.9rem !important;
  transition: background-color 0.15s ease, border-color 0.15s ease !important;
}
.stButton > button:hover {
  border-color: var(--blue) !important;
  background-color: #213450 !important;
}
.stButton > button[kind="primary"] {
  background-color: var(--blue) !important;
  border-color: var(--blue) !important;
  color: #FFFFFF !important;
  font-weight: 600 !important;
}
.stButton > button[kind="primary"]:hover {
  background-color: #2D67DE !important;
  border-color: #2D67DE !important;
}

div[data-baseweb="select"] > div,
div[data-baseweb="input"] > div,
textarea {
  background-color: var(--bg-card) !important;
  border-color: var(--border) !important;
  border-radius: var(--radius-sm) !important;
  color: var(--text-primary) !important;
}

[data-testid="stExpander"] {
  background-color: var(--bg-card) !important;
  border: 1px solid var(--border) !important;
  border-radius: var(--radius-md) !important;
}

[data-testid="stVerticalBlockBorderWrapper"] {
  border-color: var(--border) !important;
  border-radius: var(--radius-md) !important;
  background-color: var(--bg-card) !important;
}

[data-testid="stDataFrame"] {
  border: 1px solid var(--border) !important;
  border-radius: var(--radius-md) !important;
}

@media (max-width: 900px) {
  .block-container { padding: 16px 16px 32px 16px !important; }
  .soc-kpi { min-height: 88px; }
}
</style>
"""


def inject() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def sim_badge(label: str = "SIMULATED TELEMETRY — no real drone hardware connected") -> None:
    st.markdown(f'<div class="badge-sim">SIMULATED TELEMETRY · {label}</div>', unsafe_allow_html=True)
