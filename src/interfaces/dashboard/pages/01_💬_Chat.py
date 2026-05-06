"""
src/interfaces/dashboard/pages/01_💬_Chat.py

Live Chat Page
---------------
Interactive chat interface with the Guarded AI Agent.
Shows the agent's reasoning, tool calls, policy decisions, and final response
in real time — giving admins full visibility into what the agent is doing.
"""
import json
import time

import httpx
import streamlit as st

st.set_page_config(page_title="Chat — Guarded AI Agent", page_icon="💬", layout="wide")

# Shared CSS (minimal, relies on app.py having injected globals)
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap');
html, body, [data-testid="stApp"] { font-family: 'Inter', sans-serif !important; background: #0a0e1a !important; color: #f1f5f9 !important; }
[data-testid="stSidebar"] { background: linear-gradient(180deg,#0f172a 0%,#0a0e1a 100%) !important; border-right: 1px solid #2d3748 !important; }
[data-testid="stMainBlockContainer"] { padding-top: 1rem !important; padding-bottom: 0 !important; }
.stMarkdown { margin-bottom: 0 !important; }
hr { margin: 0.5rem 0 !important; }
header[data-testid="stHeader"], [data-testid="stHeader"] { display: none !important; }
</style>
""", unsafe_allow_html=True)

import os
API_BASE = os.getenv("API_BASE_URL", "http://localhost:8000")


# ---------------------------------------------------------------------------
# Session state
# ---------------------------------------------------------------------------
if "conversation_id" not in st.session_state:
    st.session_state.conversation_id = None
if "messages" not in st.session_state:
    st.session_state.messages = []
if "events" not in st.session_state:
    st.session_state.events = []


# ---------------------------------------------------------------------------
# Page Header
# ---------------------------------------------------------------------------
# Compact header
st.markdown("""
<div style="padding: 0; margin-bottom: -1rem;">
    <h2 style="font-size: 1.2rem; font-weight: 600; margin: 0; color: var(--text-primary);">
        Live Agent Chat
    </h2>
</div>
""", unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Layout: Chat (left) + Execution Trace (right)
# ---------------------------------------------------------------------------

def render_trace(container, events, metrics=None):
    container.empty()
    with container.container():
        if not events:
            st.markdown("""
            <div style="background:#1a2235;border:1px solid #2d3748;border-radius:12px;
                        padding:2rem;text-align:center;color:#64748b;">
                <div style="font-size:2rem;margin-bottom:0.5rem;">🔍</div>
                <div>Send a message to see the<br>policy engine in action</div>
            </div>
            """, unsafe_allow_html=True)
        else:
            if metrics:
                mc1, mc2, mc3 = st.columns(3)
                with mc1:
                    st.write(f"🔧 **{metrics['tools']}**")
                with mc2:
                    st.write(f"🚫 **{metrics['blocked']}**")
                with mc3:
                    st.write(f"💰 **${metrics['cost']:.5f}**")

            events_container = st.container(height=400)
            with events_container:
                for event in events:
                    etype = event.get("event_type", "")
                    tool = event.get("tool_name", "")
                    content = event.get("content", "")
                    decision = event.get("policy_decision", "")

                    if etype == "tool_call":
                        with st.expander(f"🔧 Tool Call: `{tool}`", expanded=False):
                            st.json(content if isinstance(content, dict) else {"args": content})

                    elif etype == "policy_decision":
                        decision_colors = {
                            "ALLOWED": ("#10b981", "✅"),
                            "BLOCKED": ("#ef4444", "🚫"),
                            "PENDING_APPROVAL": ("#f59e0b", "⏳"),
                            "VALIDATION_FAILED": ("#f59e0b", "❌"),
                            "INJECTION_DETECTED": ("#8b5cf6", "⚠️"),
                        }
                        color, icon = decision_colors.get(decision, ("#94a3b8", "ℹ️"))
                        st.markdown(
                            f'<div style="background:rgba(0,0,0,0.2);border-left:3px solid {color};'
                            f'border-radius:0 8px 8px 0;padding:0.5rem 0.75rem;margin:0.25rem 0;'
                            f'font-size:0.8rem;">'
                            f'<span style="color:{color};font-weight:600;">{icon} {decision}</span>'
                            f'<div style="color:#94a3b8;margin-top:0.2rem;font-size:0.75rem;">{content or ""}</div>'
                            f'</div>',
                            unsafe_allow_html=True
                        )

                    elif etype == "tool_result":
                        with st.expander(f"📤 Result: `{tool}`", expanded=False):
                            st.code(str(content)[:500], language=None)

                    elif etype == "error":
                        st.error(f"⚠️ Error{f' ({tool})' if tool else ''}: {content}")


col_chat, col_trace = st.columns([3, 2])

# Render Trace Placeholder
with col_trace:
    trace_placeholder = st.empty()
    render_trace(trace_placeholder, st.session_state.events, st.session_state.get("last_metrics"))

with col_chat:
    # Conversation ID display + new chat button
    c1, c2 = st.columns([3, 1])
    with c1:
        if st.session_state.conversation_id:
            st.markdown(
                f'<div style="font-size:0.7rem; color:#64748b; font-family:monospace;">'
                f'Session: {st.session_state.conversation_id[:8]}...</div>',
                unsafe_allow_html=True
            )
    with c2:
        if st.button("🔄 New Chat", use_container_width=True):
            st.session_state.conversation_id = None
            st.session_state.messages = []
            st.session_state.events = []
            if "last_metrics" in st.session_state:
                del st.session_state["last_metrics"]
            st.rerun()

    # Chat history display
    chat_container = st.container(height=400)
    with chat_container:
        for msg in st.session_state.messages:
            if msg["role"] == "user":
                st.markdown(
                    f'<div class="chat-user" style="background:linear-gradient(135deg,#3b82f6,#1d4ed8);'
                    f'border-radius:18px 18px 4px 18px;padding:0.75rem 1rem;margin:0.5rem 0;'
                    f'color:white;max-width:85%;margin-left:auto;">{msg["content"]}</div>',
                    unsafe_allow_html=True
                )
            else:
                st.markdown(
                    f'<div style="background:#1a2235;border:1px solid #2d3748;'
                    f'border-radius:18px 18px 18px 4px;padding:0.75rem 1rem;margin:0.5rem 0;'
                    f'color:#f1f5f9;max-width:85%;">{msg["content"]}</div>',
                    unsafe_allow_html=True
                )

        # Check if the last message was from the user (meaning we need to stream the agent's response)
        if st.session_state.messages and st.session_state.messages[-1]["role"] == "user":
            # Call the API using SSE
            with st.status("Agent is working...", expanded=True) as status:
                try:
                    payload = {
                        "message": st.session_state.messages[-1]["content"],
                        "conversation_id": st.session_state.conversation_id,
                    }
                    st.write("Streaming execution trace...")
                    
                    with httpx.Client() as client:
                        with client.stream("POST", f"{API_BASE}/api/chat/stream", json=payload, timeout=300.0) as resp:
                            resp.raise_for_status()
                            for line in resp.iter_lines():
                                if line.startswith("data: "):
                                    data_str = line[6:]
                                    data = json.loads(data_str)
                                    
                                    if data["type"] == "event":
                                        st.session_state.events.append(data["data"])
                                        # Update UI live!
                                        render_trace(trace_placeholder, st.session_state.events, st.session_state.get("last_metrics"))
                                        
                                    elif data["type"] == "final":
                                        final_resp = data["data"]
                                        st.session_state.conversation_id = final_resp["conversation_id"]
                                        st.session_state.messages.append({
                                            "role": "assistant",
                                            "content": final_resp["response"],
                                        })
                                        st.session_state.last_metrics = {
                                            "tools": final_resp.get("total_tool_calls", 0),
                                            "blocked": final_resp.get("blocked_calls", 0),
                                            "tokens": final_resp.get("input_tokens", 0) + final_resp.get("output_tokens", 0),
                                            "cost": final_resp.get("estimated_cost_usd", 0),
                                        }
                                        render_trace(trace_placeholder, st.session_state.events, st.session_state.last_metrics)
                                        
                                    elif data["type"] == "error":
                                        st.error(f"Error from agent: {data['data']}")

                    status.update(label="Complete!", state="complete", expanded=False)

                except httpx.ConnectError:
                    status.update(label="Error", state="error", expanded=False)
                    st.toast("❌ Cannot connect to the API. Make sure the backend is running on port 8000.", icon="❌")
                except httpx.HTTPStatusError as exc:
                    status.update(label="Error", state="error", expanded=False)
                    st.toast(f"❌ API error: {exc.response.status_code}", icon="❌")
                except Exception as exc:
                    status.update(label="Error", state="error", expanded=False)
                    st.toast(f"❌ Unexpected error: {exc}", icon="❌")
            st.rerun()

    # Check for pending approvals to disable chat input
    is_pending = False
    if st.session_state.conversation_id:
        try:
            resp = httpx.get(f"{API_BASE}/api/approvals/pending", timeout=2.0)
            if resp.status_code == 200:
                pending = resp.json()
                if any(p.get("conversation_id") == st.session_state.conversation_id for p in pending):
                    is_pending = True
        except:
            pass

    # Chat input
    user_input = st.chat_input("Ask the agent anything... (e.g., 'List my cloud instances')", disabled=is_pending)

    if user_input:
        # Add user message to display
        st.session_state.messages.append({"role": "user", "content": user_input})
        st.session_state.events = [] # Clear trace for new turn
        # Reset cost metrics on every run (Issue 5)
        st.session_state.last_metrics = {"tools": 0, "blocked": 0, "tokens": 0, "cost": 0.0}
        render_trace(trace_placeholder, st.session_state.events, st.session_state.last_metrics)
        st.rerun()



# ---------------------------------------------------------------------------
# Sidebar — suggested prompts
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("#### 💡 Try These Prompts")
    prompts = [
        "List all running cloud instances",
        "Get a cost report for the current month",
        "Provision a new server called 'test-server'",
        "Delete the S3 bucket 'dev-test-data'",
        "Update the billing tier to enterprise",
    ]
    for prompt in prompts:
        if st.button(prompt, use_container_width=True, key=f"prompt_{prompt[:20]}"):
            st.session_state.messages.append({"role": "user", "content": prompt})
            st.rerun()
