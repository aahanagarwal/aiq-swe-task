"""
src/interfaces/dashboard/pages/02_🛡️_Policies.py

Policy Management Page
-----------------------
Admins can create, toggle (enable/disable), and delete guardrail rules.
Rule changes take effect on the very next tool call (instant propagation).
"""
import json

import httpx
import streamlit as st

st.set_page_config(page_title="Policies — Guarded AI Agent", page_icon="🛡️", layout="wide")
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap');
html, body, [data-testid="stApp"] { font-family: 'Inter', sans-serif !important; background: #0a0e1a !important; color: #f1f5f9 !important; }
[data-testid="stSidebar"] { background: linear-gradient(180deg,#0f172a 0%,#0a0e1a 100%) !important; border-right: 1px solid #2d3748 !important; }
.stButton button { border-radius: 8px !important; }
</style>
""", unsafe_allow_html=True)

import os
API_BASE = os.getenv("API_BASE_URL", "http://localhost:8000")


def fetch_policies():
    try:
        resp = httpx.get(f"{API_BASE}/api/policies", timeout=5.0)
        resp.raise_for_status()
        return resp.json()
    except Exception as exc:
        st.error(f"Failed to fetch policies: {exc}")
        return []


def fetch_tools():
    try:
        resp = httpx.get(f"{API_BASE}/api/tools", timeout=5.0)
        if resp.status_code == 200:
            return [t["name"] for t in resp.json()]
    except Exception:
        pass
    return []


# ---------------------------------------------------------------------------
# Page Header
# ---------------------------------------------------------------------------
st.markdown("""
<div style="padding: 0 0 1rem 0;">
    <h1 style="font-size:1.5rem;font-weight:600;margin:0;color:var(--text-primary);">
        Policy Guardrails
    </h1>
    <p style="color:var(--text-muted);margin:0;font-size:0.9rem;">
        Rules are evaluated in priority order: BLOCK → INPUT_VALIDATION → HUMAN_APPROVAL. 
        Changes take effect <strong style="color:var(--accent-green);">instantly</strong>.
    </p>
</div>
""", unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Summary metrics
# ---------------------------------------------------------------------------
policies = fetch_policies()
active = [p for p in policies if p["is_active"]]
by_type = {}
for p in policies:
    by_type[p["rule_type"]] = by_type.get(p["rule_type"], 0) + 1

m1, m2, m3, m4, m5 = st.columns(5)
with m1:
    st.metric("Total Rules", len(policies))
with m2:
    st.metric("Active", len(active))
with m3:
    st.metric("🚫 Block Rules", by_type.get("BLOCK", 0))
with m4:
    st.metric("⏳ Approvals", by_type.get("HUMAN_APPROVAL", 0))
with m5:
    st.metric("✅ Validations", by_type.get("INPUT_VALIDATION", 0))

st.markdown("---")

# ---------------------------------------------------------------------------
# Create New Rule
# ---------------------------------------------------------------------------
with st.expander("➕ Create New Guardrail Rule", expanded=False):
    with st.form("create_rule_form", clear_on_submit=True):
        st.markdown("#### New Rule")
        fc1, fc2 = st.columns(2)
        with fc1:
            name = st.text_input("Rule Name *", placeholder="e.g., Block bucket deletion")
        with fc2:
            rule_type = st.selectbox(
                "Rule Type *",
                ["BLOCK", "HUMAN_APPROVAL", "INPUT_VALIDATION"],
                help="BLOCK: deny entirely | HUMAN_APPROVAL: pause for admin | INPUT_VALIDATION: check args"
            )

        fc3, fc4 = st.columns(2)
        with fc3:
            tool_names = ["*"] + fetch_tools()
            tool_name = st.selectbox(
                "Target Tool *",
                tool_names,
                help="'*' applies to ALL tools"
            )
        with fc4:
            is_active = st.checkbox("Active", value=True)

        description = st.text_area(
            "Description",
            placeholder="Why does this rule exist?",
            height=68
        )

        # Validation config (only shown for INPUT_VALIDATION)
        if rule_type == "INPUT_VALIDATION":
            st.markdown("**Validation Configuration**")
            vc1, vc2 = st.columns(2)
            with vc1:
                regex_pattern = st.text_input(
                    "Regex Pattern",
                    placeholder=r"^[a-zA-Z0-9\-]+$",
                    help="Applied via re.fullmatch()"
                )
                argument_name = st.text_input(
                    "Argument Name",
                    placeholder="e.g., server_name (leave blank for all args)"
                )
            with vc2:
                max_value = st.number_input("Max Value", value=0.0, help="For numeric args")
                min_value = st.number_input("Min Value", value=0.0)
            error_message = st.text_input(
                "Error Message",
                value="Input validation failed.",
                help="Shown to the agent when validation fails"
            )
        else:
            regex_pattern = argument_name = error_message = ""
            max_value = min_value = 0.0

        submitted = st.form_submit_button("🛡️ Create Rule", use_container_width=True, type="primary")

        if submitted:
            if not name or not tool_name:
                st.error("Rule Name and Target Tool are required.")
            else:
                payload = {
                    "name": name,
                    "description": description,
                    "rule_type": rule_type,
                    "tool_name": tool_name,
                    "is_active": is_active,
                }
                if rule_type == "INPUT_VALIDATION":
                    payload["validation_config"] = {
                        "regex_pattern": regex_pattern or None,
                        "argument_name": argument_name or None,
                        "max_value": max_value if max_value != 0.0 else None,
                        "min_value": min_value if min_value != 0.0 else None,
                        "error_message": error_message,
                    }
                try:
                    resp = httpx.post(f"{API_BASE}/api/policies", json=payload, timeout=5.0)
                    resp.raise_for_status()
                    st.toast(f"✅ Rule '{name}' created successfully!")
                    time.sleep(0.5)
                    st.rerun()
                except httpx.HTTPStatusError as exc:
                    st.toast(f"Error: {exc.response.status_code}", icon="❌")
                except Exception as exc:
                    st.toast(f"Error: {exc}", icon="❌")

st.markdown("---")
st.markdown("#### Active Guardrails")

# ---------------------------------------------------------------------------
# Rules List
# ---------------------------------------------------------------------------
if not policies:
    st.markdown("""
    <div style="background:#1a2235;border:1px solid #2d3748;border-radius:12px;
                padding:2rem;text-align:center;color:#64748b;">
        <div style="font-size:2rem;margin-bottom:0.5rem;">🛡️</div>
        <div>No guardrail rules defined yet.<br>Create your first rule above.</div>
    </div>
    """, unsafe_allow_html=True)
else:
    for rule in policies:
        rule_type = rule["rule_type"]
        is_active = rule["is_active"]

        type_colors = {
            "BLOCK": ("#ef4444", "🚫"),
            "HUMAN_APPROVAL": ("#f59e0b", "⏳"),
            "INPUT_VALIDATION": ("#3b82f6", "✅"),
        }
        color, icon = type_colors.get(rule_type, ("#94a3b8", "❓"))

        with st.expander(
            f"{icon} {rule['name']} — `{rule['tool_name']}`  {'🟢' if is_active else '🔴'}",
            expanded=False
        ):
            c1, c2, c3 = st.columns([3, 1, 1])
            with c1:
                st.markdown(f"""
                <div style="display:flex;gap:0.5rem;align-items:center;flex-wrap:wrap;margin-bottom:0.5rem;">
                    <span style="background:rgba({'239,68,68' if rule_type=='BLOCK' else '245,158,11' if rule_type=='HUMAN_APPROVAL' else '59,130,246'},0.1);
                                 color:{color};border:1px solid {color}40;border-radius:6px;
                                 padding:2px 8px;font-size:0.75rem;font-weight:600;">{rule_type}</span>
                    <span style="color:#64748b;font-size:0.8rem;">Priority: {rule['priority']}</span>
                    <span style="color:#64748b;font-size:0.8rem;">ID: {rule['id'][:8]}...</span>
                </div>
                <div style="color:#94a3b8;font-size:0.85rem;">{rule.get('description','') or 'No description'}</div>
                """, unsafe_allow_html=True)

                if rule.get("validation_config"):
                    cfg = rule["validation_config"]
                    st.markdown("**Validation Config:**")
                    st.json(cfg)

            with c2:
                toggle_label = "🔴 Disable" if is_active else "🟢 Enable"
                if st.button(toggle_label, key=f"toggle_{rule['id']}", use_container_width=True):
                    try:
                        resp = httpx.patch(
                            f"{API_BASE}/api/policies/{rule['id']}",
                            json={"is_active": not is_active},
                            timeout=5.0
                        )
                        resp.raise_for_status()
                        st.toast("Rule updated!", icon="✅")
                        time.sleep(0.5)
                        st.rerun()
                    except Exception as exc:
                        st.toast(str(exc), icon="❌")

            with c3:
                if st.button("🗑️ Delete", key=f"del_{rule['id']}", use_container_width=True):
                    try:
                        resp = httpx.delete(
                            f"{API_BASE}/api/policies/{rule['id']}",
                            timeout=5.0
                        )
                        if resp.status_code == 204:
                            st.toast("Rule deleted!", icon="🗑️")
                            time.sleep(0.5)
                            st.rerun()
                        else:
                            st.toast(f"Error: {resp.status_code}", icon="❌")
                    except Exception as exc:
                        st.toast(str(exc), icon="❌")
