"""
src/interfaces/dashboard/pages/03_⏳_Approvals.py

Human Approval Queue
---------------------
Displays all tool calls currently awaiting admin sign-off.
Admins can approve or reject each request — the waiting agent is
signaled immediately via asyncio events.

Auto-refreshes every 5 seconds to catch new incoming requests.
"""
import json

import httpx
import streamlit as st
from streamlit_autorefresh import st_autorefresh

st.set_page_config(page_title="Approvals — Guarded AI Agent", page_icon="⏳", layout="wide")
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap');
html, body, [data-testid="stApp"] { font-family: 'Inter', sans-serif !important; background: #0a0e1a !important; color: #f1f5f9 !important; }
[data-testid="stSidebar"] { background: linear-gradient(180deg,#0f172a 0%,#0a0e1a 100%) !important; border-right: 1px solid #2d3748 !important; }
</style>
""", unsafe_allow_html=True)

import os
API_BASE = os.getenv("API_BASE_URL", "http://localhost:8000")

# Auto-refresh every 5 seconds
st_autorefresh(interval=5000, key="approval_autorefresh")


# ---------------------------------------------------------------------------
# Page Header
# ---------------------------------------------------------------------------
st.markdown("""
<div style="padding: 0 0 1rem 0;">
    <h1 style="font-size:1.5rem;font-weight:600;margin:0;color:var(--text-primary);">
        Human Approval Queue
    </h1>
    <p style="color:var(--text-muted);margin:0;font-size:0.9rem;">
        Tool calls paused for your review. Auto-refreshes every 5 seconds.
    </p>
</div>
""", unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Fetch pending approvals
# ---------------------------------------------------------------------------
try:
    resp = httpx.get(f"{API_BASE}/api/approvals/pending", timeout=5.0)
    resp.raise_for_status()
    pending = resp.json()
except httpx.ConnectError:
    st.error("❌ Cannot connect to API backend.")
    st.stop()
except Exception as exc:
    st.error(f"Failed to fetch approvals: {exc}")
    pending = []

# ---------------------------------------------------------------------------
# Status indicator
# ---------------------------------------------------------------------------
if not pending:
    st.markdown("""
    <div style="background:#1a2235;border:1px solid rgba(16,185,129,0.3);border-radius:12px;
                padding:2.5rem;text-align:center;">
        <div style="font-size:2.5rem;margin-bottom:0.75rem;">✅</div>
        <div style="font-size:1.1rem;font-weight:600;color:#10b981;">All Clear</div>
        <div style="color:#64748b;margin-top:0.4rem;font-size:0.9rem;">
            No pending approvals. The agent is running freely within policy limits.
        </div>
    </div>
    """, unsafe_allow_html=True)
else:
    st.markdown(f"""
    <div style="background:rgba(245,158,11,0.1);border:1px solid rgba(245,158,11,0.3);
                border-radius:10px;padding:0.75rem 1rem;margin-bottom:1rem;">
        <span style="color:#f59e0b;font-weight:600;font-size:0.9rem;">
            ⚠️ {len(pending)} tool call(s) are waiting for your approval
        </span>
    </div>
    """, unsafe_allow_html=True)

    for approval in pending:
        tool_name = approval["tool_name"]
        args = approval["arguments"]
        rule = approval["rule_name"]
        conv_id = approval["conversation_id"]
        created = approval["created_at"]

        with st.container():
            st.markdown(f"""
            <div style="background:#1a2235;border:1px solid rgba(245,158,11,0.4);
                        border-radius:12px;padding:1.25rem;margin:0.75rem 0;">
                <div style="display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:0.5rem;">
                    <div>
                        <div style="font-size:1rem;font-weight:600;color:#f1f5f9;">
                            🔧 <code style="background:rgba(59,130,246,0.15);color:#60a5fa;
                                          border-radius:4px;padding:2px 6px;">{tool_name}</code>
                        </div>
                        <div style="font-size:0.8rem;color:#64748b;margin-top:0.25rem;">
                            Triggered by rule: <strong style="color:#f59e0b;">{rule}</strong>
                            &nbsp;|&nbsp; Session: <code style="font-size:0.7rem;">{conv_id[:8]}...</code>
                            &nbsp;|&nbsp; {created[:16].replace('T',' ')}
                        </div>
                    </div>
                    <span style="background:rgba(245,158,11,0.15);color:#f59e0b;
                                 border:1px solid rgba(245,158,11,0.3);border-radius:9999px;
                                 padding:0.2rem 0.75rem;font-size:0.75rem;font-weight:600;">
                        PENDING REVIEW
                    </span>
                </div>
            </div>
            """, unsafe_allow_html=True)

            # Arguments display
            with st.expander("📋 Tool Arguments", expanded=True):
                st.json(args)

            # Admin comment + decision buttons
            comment = st.text_input(
                "Admin Comment (optional)",
                key=f"comment_{approval['id']}",
                placeholder="Reason for your decision..."
            )

            btn_col1, btn_col2, _ = st.columns([1, 1, 3])

            with btn_col1:
                if st.button(
                    "✅ Approve",
                    key=f"approve_{approval['id']}",
                    use_container_width=True,
                    type="primary",
                ):
                    try:
                        r = httpx.post(
                            f"{API_BASE}/api/approvals/{approval['id']}/approve",
                            json={"admin_comment": comment},
                            timeout=5.0,
                        )
                        r.raise_for_status()
                        st.toast(f"✅ Approved `{tool_name}`. Agent will resume.", icon="✅")
                        time.sleep(0.5)
                        st.rerun()
                    except Exception as exc:
                        st.toast(f"Error: {exc}", icon="❌")

            with btn_col2:
                if st.button(
                    "❌ Reject",
                    key=f"reject_{approval['id']}",
                    use_container_width=True,
                ):
                    try:
                        r = httpx.post(
                            f"{API_BASE}/api/approvals/{approval['id']}/reject",
                            json={"admin_comment": comment},
                            timeout=5.0,
                        )
                        r.raise_for_status()
                        st.toast(f"❌ Rejected `{tool_name}`.", icon="🚫")
                        time.sleep(0.5)
                        st.rerun()
                    except Exception as exc:
                        st.toast(f"Error: {exc}", icon="❌")

            st.markdown("<hr style='border-color:#2d3748;margin:1rem 0;'>", unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Sidebar — info
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("""
    #### ℹ️ How Approvals Work
    
    1. Agent decides to call a tool
    2. Policy Engine detects a **HUMAN_APPROVAL** rule
    3. Execution is **paused** — agent waits
    4. This page shows the pending request
    5. You click **Approve** or **Reject**
    6. Agent is instantly signaled to continue
    
    ---
    
    **Timeout**: If not reviewed within 5 minutes, 
    the request is automatically rejected.
    """)
