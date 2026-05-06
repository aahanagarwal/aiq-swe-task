"""
src/interfaces/dashboard/pages/06_🔌_MCP_Servers.py
"""
import httpx
import streamlit as st

st.set_page_config(page_title="MCP Servers — Guarded AI Agent", page_icon="🔌", layout="wide")

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap');
html, body, [data-testid="stApp"] { font-family: 'Inter', sans-serif !important; background: #0a0e1a !important; color: #f1f5f9 !important; }
[data-testid="stSidebar"] { background: linear-gradient(180deg,#0f172a 0%,#0a0e1a 100%) !important; border-right: 1px solid #2d3748 !important; }
[data-testid="stMainBlockContainer"] { padding-top: 1rem !important; padding-bottom: 1rem !important; }
header[data-testid="stHeader"], [data-testid="stHeader"], #MainMenu, footer { display: none !important; }
.stMarkdown { margin-bottom: 0 !important; }
hr { margin: 1rem 0 !important; border-color: var(--border) !important; }
</style>
""", unsafe_allow_html=True)

import os
API_BASE = os.getenv("API_BASE_URL", "http://localhost:8000")

st.markdown("""
<div style="padding: 0 0 1rem 0;">
    <h2 style="font-size: 1.5rem; font-weight: 600; margin: 0; color: var(--text-primary);">
        🔌 Add External MCP Server
    </h2>
    <p style="color: var(--text-muted); margin: 0.5rem 0 0 0; font-size: 0.9rem;">
        Connect a new Model Context Protocol server. The agent will automatically discover and use its tools.
    </p>
</div>
""", unsafe_allow_html=True)

with st.form("add_mcp_server_form"):
    st.markdown("### Server Configuration")
    
    server_id = st.text_input("Server ID", placeholder="e.g., github, local_db, weather_api")
    command = st.text_input("Command", placeholder="e.g., npx, python, docker")
    args_str = st.text_input("Arguments", placeholder="e.g., -y @modelcontextprotocol/server-github")
    
    st.markdown("### Environment Variables (Optional)")
    env_str = st.text_area("Key=Value pairs (one per line)", placeholder="GITHUB_PERSONAL_ACCESS_TOKEN=ghp_...\nDB_PASSWORD=secret")
    
    submitted = st.form_submit_button("🔌 Connect Server", type="primary", use_container_width=True)
    
    if submitted:
        if not server_id or not command:
            st.error("Server ID and Command are required.")
        else:
            import shlex
            args = shlex.split(args_str)
            
            env = {}
            for line in env_str.split("\n"):
                if "=" in line:
                    k, v = line.split("=", 1)
                    env[k.strip()] = v.strip()
                    
            payload = {
                "server_id": server_id,
                "command": command,
                "args": args,
                "env": env
            }
            
            with st.spinner(f"Connecting to {server_id}..."):
                try:
                    resp = httpx.post(f"{API_BASE}/api/servers", json=payload, timeout=30.0)
                    if resp.status_code == 200:
                        st.success(f"✅ Successfully connected to {server_id}! Tools have been auto-discovered.")
                        st.balloons()
                    else:
                        st.error(f"Failed to connect: {resp.text}")
                except Exception as e:
                    st.error(f"Connection error: {e}")

st.markdown("---")
st.markdown("### 🔍 Currently Discovered Tools")
try:
    resp = httpx.get(f"{API_BASE}/api/tools")
    if resp.status_code == 200:
        tools = resp.json()
        if not tools:
            st.info("No tools discovered yet.")
        else:
            for t in tools:
                st.markdown(f"- **{t['name']}** *(from `{t['server_id']}`)*: {t['description']}")
except:
    st.warning("Could not fetch tools. Make sure the backend is running.")
