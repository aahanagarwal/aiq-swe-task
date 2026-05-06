"""
src/interfaces/dashboard/app.py

Streamlit Dashboard — Main Entry Point
=========================================
The admin control plane for the Guarded AI Agent.

Pages:
  1. 💬 Chat          — Live chat with the agent + execution trace
  2. 🛡️ Policies      — Rule management (create, toggle, delete)
  3. ⏳ Approvals     — Human-in-the-loop approval queue
  4. 📊 Audit Log     — Full execution history
  5. 💰 Cost Dashboard — Token usage and cost analytics

Run with:
  streamlit run src/interfaces/dashboard/app.py

The dashboard communicates with the FastAPI backend via HTTP.
"""

import streamlit as st

# ---------------------------------------------------------------------------
# Page Configuration — Must be the first Streamlit call
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="Guarded AI Agent",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---------------------------------------------------------------------------
# Global CSS — Premium Dark Mode Design
# ---------------------------------------------------------------------------
st.markdown("""
<style>
/* ── Imports ── */
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap');

/* ── Root Variables ── */
:root {
    --bg-primary: #0a0e1a;
    --bg-secondary: #111827;
    --bg-card: transparent;
    --bg-card-hover: rgba(255, 255, 255, 0.03);
    --accent-blue: #3b82f6;
    --accent-green: #10b981;
    --accent-red: #ef4444;
    --accent-yellow: #f59e0b;
    --text-primary: #f8fafc;
    --text-secondary: #94a3b8;
    --text-muted: #64748b;
    --border: rgba(255, 255, 255, 0.1);
    --border-light: rgba(255, 255, 255, 0.15);
}

/* ── Base ── */
html, body, [data-testid="stApp"] {
    font-family: 'Inter', -apple-system, sans-serif !important;
    background-color: var(--bg-primary) !important;
    color: var(--text-primary) !important;
}

/* ── Main content spacing ── */
[data-testid="stMainBlockContainer"] {
    padding-top: 0.5rem !important;
    padding-bottom: 0.5rem !important;
    max-width: 900px !important;
}

/* ── Headers ── */
h1, h2, h3, h4 {
    margin-top: 0 !important;
    padding-top: 0 !important;
}

/* ── Streamlit overrides for minimalist feel ── */
.stMetric {
    background: var(--bg-card) !important;
    border: 1px solid var(--border) !important;
    border-radius: 8px !important;
    padding: 1rem !important;
}
.stMetric label { color: var(--text-secondary) !important; font-size: 0.8rem !important; }
.stMetric [data-testid="metric-container"] { color: var(--text-primary) !important; }

div[data-testid="stMetricValue"] > div {
    font-size: 1.5rem !important;
    font-weight: 500 !important;
}

/* ── Inputs & Buttons ── */
.stTextInput input, .stTextArea textarea, .stSelectbox select {
    background: var(--bg-secondary) !important;
    border: 1px solid var(--border) !important;
    color: var(--text-primary) !important;
    border-radius: 6px !important;
}

.stButton button {
    border-radius: 6px !important;
    font-weight: 500 !important;
    background: var(--bg-secondary) !important;
    border: 1px solid var(--border) !important;
    color: var(--text-primary) !important;
}
.stButton button:hover {
    border-color: var(--border-light) !important;
    background: var(--bg-card-hover) !important;
}

/* Primary button */
.stButton button[kind="primary"] {
    background: var(--accent-blue) !important;
    border: none !important;
    color: white !important;
}
.stButton button[kind="primary"]:hover {
    background: #2563eb !important;
}

/* ── Expander ── */
[data-testid="stExpander"] {
    background: transparent !important;
    border: 1px solid var(--border) !important;
    border-radius: 8px !important;
}

/* ── DataFrame ── */
[data-testid="stDataFrame"] {
    border: 1px solid var(--border) !important;
    border-radius: 8px !important;
}

hr { border-color: var(--border) !important; margin: 1.5rem 0 !important; }
.stAlert { border-radius: 8px !important; }

/* ── Hide Streamlit Header & Menu ── */
header[data-testid="stHeader"], [data-testid="stHeader"], #MainMenu, footer {
    display: none !important;
}
</style>
""", unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Sidebar Navigation Header
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("""
    <div style="text-align: center; padding: 1.5rem 0 1rem 0;">
        <div style="font-size: 2.5rem;">🛡️</div>
        <div style="font-size: 1.2rem; font-weight: 700; color: #f1f5f9; margin-top: 0.5rem;">
            Guarded AI Agent
        </div>
        <div style="font-size: 0.75rem; color: #64748b; margin-top: 0.25rem;">
            Policy Control Plane
        </div>
    </div>
    <hr style="border-color: #2d3748; margin: 0.5rem 0 1rem 0;">
    """, unsafe_allow_html=True)

    # API connectivity indicator
    import httpx
    try:
        import os
        api_base = os.getenv("API_BASE_URL", "http://localhost:8000")
        resp = httpx.get(f"{api_base}/health", timeout=2.0)
        if resp.status_code == 200:
            health = resp.json()
            servers = health.get("mcp_servers", [])
            tools = health.get("tools_discovered", 0)
            llm_ready = health.get("llm_ready", False)
            st.markdown(f"""
            <div style="background: rgba(16,185,129,0.1); border: 1px solid rgba(16,185,129,0.3); 
                        border-radius: 8px; padding: 0.75rem; margin-bottom: 1rem;">
                <div style="font-size: 0.75rem; color: #10b981; font-weight: 600;">
                    <span class="status-dot status-online"></span>API CONNECTED
                </div>
                <div style="font-size: 0.7rem; color: #64748b; margin-top: 0.4rem;">
                    🔌 {len(servers)} MCP servers &nbsp;|&nbsp; 🔧 {tools} tools<br>
                    🤖 LLM: {'Ready' if llm_ready else 'No API key'}
                </div>
            </div>
            """, unsafe_allow_html=True)
        else:
            raise Exception("Bad status")
    except Exception:
        st.markdown("""
        <div style="background: rgba(239,68,68,0.1); border: 1px solid rgba(239,68,68,0.3); 
                    border-radius: 8px; padding: 0.75rem; margin-bottom: 1rem;">
            <div style="font-size: 0.75rem; color: #ef4444; font-weight: 600;">
                <span class="status-dot status-offline"></span>API OFFLINE
            </div>
            <div style="font-size: 0.7rem; color: #64748b; margin-top: 0.3rem;">
                Start backend: uvicorn src.interfaces.api.main:app
            </div>
        </div>
        """, unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Main Content
# ---------------------------------------------------------------------------
st.markdown(f"""
<div style="text-align: center; padding: 2rem 1rem 1rem 1rem;">
    <div style="font-size: 3.5rem; margin-bottom: 1rem;">🛡️</div>
    <h1 style="font-size: 2.2rem; font-weight: 600; margin: 0; color: var(--text-primary); letter-spacing: -0.02em;">
        Guarded AI Agent
    </h1>
    <p style="color: var(--text-secondary); font-size: 1rem; max-width: 550px; margin: 0.5rem auto 2rem auto; line-height: 1.5;">
        The enterprise control plane for secure, audited, and policy-compliant AI tool execution.
    </p>
</div>
""", unsafe_allow_html=True)

# Quick Navigation Buttons
c1, c2, c3 = st.columns(3)
with c1:
    if st.button("💬 Start Chatting", use_container_width=True, type="primary"):
        st.switch_page("pages/01_💬_Chat.py")
with c2:
    if st.button("🛡️ Manage Policies", use_container_width=True):
        st.switch_page("pages/02_🛡️_Policies.py")
with c3:
    if st.button("⏳ Review Approvals", use_container_width=True):
        st.switch_page("pages/03_⏳_Approvals.py")

st.markdown("<div style='margin-top: 2rem;'></div>", unsafe_allow_html=True)

# System Status / Overview
st.markdown("### System Overview")
col1, col2, col3 = st.columns(3)

# We'll fetch some quick stats for the home page
import httpx
try:
    import os
    api_base = os.getenv("API_BASE_URL", "http://localhost:8000")
    
    # Policies count
    p_resp = httpx.get(f"{api_base}/api/policies", timeout=2.0)
    policies_count = len(p_resp.json()) if p_resp.status_code == 200 else 0
    
    # Pending approvals
    a_resp = httpx.get(f"{api_base}/api/approvals/pending", timeout=2.0)
    approvals_count = len(a_resp.json()) if a_resp.status_code == 200 else 0
    
    # Audit log total
    s_resp = httpx.get(f"{api_base}/api/audit-log/stats", timeout=2.0)
    total_events = s_resp.json().get("total", 0) if s_resp.status_code == 200 else 0

    with col1:
        st.metric("Active Policies", policies_count)
    with col2:
        st.metric("Pending Approvals", approvals_count)
    with col3:
        st.metric("Audit Events", total_events)
except Exception:
    st.info("Start the backend to see live system metrics.")

st.markdown("---")
st.markdown("""
<div style="color: var(--text-muted); font-size: 0.8rem; text-align: center;">
    Guarded AI Agent v1.0.0 &nbsp;|&nbsp; Enterprise Security Layer for LLMs
</div>
""", unsafe_allow_html=True)
