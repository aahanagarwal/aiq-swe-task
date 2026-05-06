"""
src/interfaces/dashboard/pages/04_📊_Audit_Log.py

Audit Log Page
---------------
Complete, filterable view of all tool calls that have passed through
the Policy Engine. Color-coded by decision type.
"""
from datetime import datetime

import httpx
import pandas as pd
import streamlit as st

st.set_page_config(page_title="Audit Log — Guarded AI Agent", page_icon="📊", layout="wide")
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap');
html, body, [data-testid="stApp"] { font-family: 'Inter', sans-serif !important; background: #0a0e1a !important; color: #f1f5f9 !important; }
[data-testid="stSidebar"] { background: linear-gradient(180deg,#0f172a 0%,#0a0e1a 100%) !important; border-right: 1px solid #2d3748 !important; }
</style>
""", unsafe_allow_html=True)

import os
API_BASE = os.getenv("API_BASE_URL", "http://localhost:8000")


# ---------------------------------------------------------------------------
# Page Header
# ---------------------------------------------------------------------------
st.markdown("""
<div style="padding: 0 0 1rem 0;">
    <h1 style="font-size:1.5rem;font-weight:600;margin:0;color:var(--text-primary);">
        Audit & Execution Log
    </h1>
    <p style="color:var(--text-muted);margin:0;font-size:0.9rem;">
        Every tool call that passed through the Policy Engine, with full context.
    </p>
</div>
""", unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Stats from API
# ---------------------------------------------------------------------------
try:
    stats_resp = httpx.get(f"{API_BASE}/api/audit-log/stats", timeout=5.0)
    if stats_resp.status_code == 200:
        stats = stats_resp.json()
        breakdown = stats.get("breakdown", {})
        total = stats.get("total", 0)

        m1, m2, m3, m4, m5 = st.columns(5)
        with m1:
            st.metric("Total Events", total)
        with m2:
            st.metric("✅ Allowed", breakdown.get("ALLOWED", 0))
        with m3:
            st.metric("🚫 Blocked", breakdown.get("BLOCKED", 0))
        with m4:
            st.metric("⏳ Pending", breakdown.get("PENDING_APPROVAL", 0))
        with m5:
            allowed_pct = stats.get("allowed_pct", 0)
            st.metric("Allow Rate", f"{allowed_pct}%")
except Exception:
    pass

st.markdown("---")

# ---------------------------------------------------------------------------
# Filters
# ---------------------------------------------------------------------------
f1, f2, f3 = st.columns([2, 2, 1])
with f1:
    decision_filter = st.selectbox(
        "Filter by Decision",
        ["ALL", "ALLOWED", "BLOCKED", "PENDING_APPROVAL", "VALIDATION_FAILED",
         "INJECTION_DETECTED", "APPROVED", "REJECTED", "TIMEOUT"],
        index=0,
    )
with f2:
    conv_filter = st.text_input("Filter by Conversation ID", placeholder="Leave blank for all")
with f3:
    limit = st.selectbox("Limit", [50, 100, 200, 500], index=0)

# ---------------------------------------------------------------------------
# Fetch log entries
# ---------------------------------------------------------------------------
try:
    params = {"limit": limit}
    if decision_filter != "ALL":
        params["decision"] = decision_filter
    if conv_filter:
        params["conversation_id"] = conv_filter

    resp = httpx.get(f"{API_BASE}/api/audit-log", params=params, timeout=10.0)
    resp.raise_for_status()
    entries = resp.json()
except httpx.ConnectError:
    st.error("❌ Cannot connect to API backend.")
    st.stop()
except Exception as exc:
    st.error(f"Failed to fetch audit log: {exc}")
    entries = []

# ---------------------------------------------------------------------------
# Display as styled dataframe + detail expanders
# ---------------------------------------------------------------------------
if not entries:
    st.markdown("""
    <div style="background:#1a2235;border:1px solid #2d3748;border-radius:12px;
                padding:2rem;text-align:center;color:#64748b;">
        <div style="font-size:2rem;margin-bottom:0.5rem;">📭</div>
        <div>No audit log entries yet. Start a chat to generate events.</div>
    </div>
    """, unsafe_allow_html=True)
else:
    # Build a clean dataframe for overview
    rows = []
    for e in entries:
        ts = e.get("timestamp", "")
        if ts:
            try:
                ts = datetime.fromisoformat(ts.replace("Z", "+00:00")).strftime("%m/%d %H:%M:%S")
            except Exception:
                pass

        decision = e.get("policy_decision", "")
        decision_emoji = {
            "ALLOWED": "✅",
            "BLOCKED": "🚫",
            "PENDING_APPROVAL": "⏳",
            "APPROVED": "👍",
            "REJECTED": "👎",
            "VALIDATION_FAILED": "❌",
            "INJECTION_DETECTED": "⚠️",
            "TIMEOUT": "⏰",
        }.get(decision, "❓")

        rows.append({
            "Time": ts,
            "Tool": e.get("tool_name", ""),
            "Server": e.get("server_id", ""),
            "Decision": f"{decision_emoji} {decision}",
            "Rule": e.get("rule_applied", "") or "—",
            "Duration (ms)": e.get("duration_ms", 0),
            "Conv. ID": e.get("conversation_id", "")[:8] + "...",
        })

    df = pd.DataFrame(rows)

    st.markdown(f"**{len(entries)} entries**")
    st.dataframe(
        df,
        use_container_width=True,
        height=300,
        column_config={
            "Decision": st.column_config.TextColumn(width="medium"),
            "Duration (ms)": st.column_config.NumberColumn(format="%d ms"),
        },
        hide_index=True,
    )

    # Detail view for individual entries
    st.markdown("#### 🔍 Entry Details")
    for i, entry in enumerate(entries[:20]):  # Show details for top 20
        decision = entry.get("policy_decision", "")
        tool = entry.get("tool_name", "")
        ts = entry.get("timestamp", "")[:16].replace("T", " ")

        decision_colors = {
            "ALLOWED": "#10b981",
            "BLOCKED": "#ef4444",
            "PENDING_APPROVAL": "#f59e0b",
            "VALIDATION_FAILED": "#f59e0b",
            "INJECTION_DETECTED": "#8b5cf6",
            "APPROVED": "#10b981",
            "REJECTED": "#ef4444",
            "TIMEOUT": "#94a3b8",
        }
        color = decision_colors.get(decision, "#94a3b8")

        with st.expander(f"{ts} — `{tool}` — {decision}", expanded=False):
            dc1, dc2 = st.columns(2)
            with dc1:
                st.markdown(f"**Decision:** <span style='color:{color};font-weight:600;'>{decision}</span>", unsafe_allow_html=True)
                st.markdown(f"**Tool:** `{tool}`")
                st.markdown(f"**Server:** `{entry.get('server_id','')}`")
                st.markdown(f"**Duration:** {entry.get('duration_ms',0)} ms")
                if entry.get("rule_applied"):
                    st.markdown(f"**Rule Triggered:** `{entry['rule_applied']}`")

            with dc2:
                st.markdown("**Arguments:**")
                st.json(entry.get("arguments", {}))

            if entry.get("rejection_reason"):
                st.markdown(f"""
                <div style="background:rgba(239,68,68,0.1);border:1px solid rgba(239,68,68,0.3);
                            border-radius:8px;padding:0.75rem;margin-top:0.5rem;font-size:0.85rem;">
                    <strong>Rejection Reason:</strong><br>{entry['rejection_reason']}
                </div>
                """, unsafe_allow_html=True)

            if entry.get("execution_result"):
                st.markdown("**Execution Result:**")
                st.json(entry["execution_result"])

            if entry.get("execution_error"):
                st.error(f"**Execution Error:** {entry['execution_error']}")
