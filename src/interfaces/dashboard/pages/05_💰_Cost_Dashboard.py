"""
src/interfaces/dashboard/pages/05_💰_Cost_Dashboard.py

Cost & Token Usage Dashboard
------------------------------
Shows LLM token consumption and estimated USD cost over time.
Uses Plotly charts for an interactive, premium look.
"""
from datetime import datetime

import httpx
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(page_title="Cost Dashboard — Guarded AI Agent", page_icon="💰", layout="wide")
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
        Cost & Token Dashboard
    </h1>
    <p style="color:var(--text-muted);margin:0;font-size:0.9rem;">
        Token consumption and estimated USD cost for all LLM calls.
        Pricing: Llama 3.3 70B (Groq) — $0.59/M input, $0.79/M output.
    </p>
</div>
""", unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Fetch cost summary
# ---------------------------------------------------------------------------
try:
    resp = httpx.get(f"{API_BASE}/api/cost-summary", timeout=5.0)
    resp.raise_for_status()
    summary = resp.json()
except httpx.ConnectError:
    st.error("❌ Cannot connect to API backend.")
    st.stop()
except Exception as exc:
    st.error(f"Failed to fetch cost data: {exc}")
    summary = {}

# ---------------------------------------------------------------------------
# Top-level metrics
# ---------------------------------------------------------------------------
m1, m2, m3, m4, m5 = st.columns(5)
with m1:
    st.metric(
        "💬 Total API Calls",
        f"{summary.get('total_calls', 0):,}",
    )
with m2:
    st.metric(
        "📥 Input Tokens",
        f"{summary.get('total_input_tokens', 0):,}",
    )
with m3:
    st.metric(
        "📤 Output Tokens",
        f"{summary.get('total_output_tokens', 0):,}",
    )
with m4:
    st.metric(
        "🔢 Total Tokens",
        f"{summary.get('total_tokens', 0):,}",
    )
with m5:
    cost = summary.get("estimated_cost_usd", 0)
    st.metric(
        "💵 Estimated Cost",
        f"${cost:.6f}",
        help="Based on Groq's published pricing for llama-3.3-70b-versatile",
    )

st.markdown("---")

# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------

# Pie chart: input vs output tokens
if summary.get("total_tokens", 0) > 0:
    col_pie, col_bar = st.columns(2)

    with col_pie:
        st.markdown("#### Token Distribution")
        fig_pie = go.Figure(data=[go.Pie(
            labels=["Input Tokens", "Output Tokens"],
            values=[
                summary.get("total_input_tokens", 0),
                summary.get("total_output_tokens", 0),
            ],
            hole=0.6,
            marker_colors=["#3b82f6", "#8b5cf6"],
            textinfo="label+percent",
            textfont_color="white",
        )])
        fig_pie.update_layout(
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font_color="#f1f5f9",
            margin=dict(t=20, b=20, l=20, r=20),
            showlegend=False,
            height=300,
            annotations=[dict(
                text=f"${cost:.5f}",
                x=0.5, y=0.5,
                font_size=16,
                font_color="#10b981",
                showarrow=False,
            )],
        )
        st.plotly_chart(fig_pie, use_container_width=True)

    with col_bar:
        st.markdown("#### Cost Breakdown")

        input_cost = (summary.get("total_input_tokens", 0) / 1_000_000) * 0.59
        output_cost = (summary.get("total_output_tokens", 0) / 1_000_000) * 0.79

        fig_bar = go.Figure(data=[
            go.Bar(
                name="Input Cost",
                x=["Input", "Output"],
                y=[input_cost, output_cost],
                marker_color=["#3b82f6", "#8b5cf6"],
                text=[f"${input_cost:.6f}", f"${output_cost:.6f}"],
                textposition="outside",
                textfont_color="white",
            ),
        ])
        fig_bar.update_layout(
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(26,34,53,0.5)",
            font_color="#f1f5f9",
            yaxis=dict(
                gridcolor="#2d3748",
                tickformat="$.6f",
                title="Cost (USD)",
            ),
            xaxis=dict(title="Token Type"),
            showlegend=False,
            height=300,
            margin=dict(t=40, b=20, l=20, r=20),
        )
        st.plotly_chart(fig_bar, use_container_width=True)

else:
    st.markdown("""
    <div style="background:#1a2235;border:1px solid #2d3748;border-radius:12px;
                padding:2.5rem;text-align:center;color:#64748b;">
        <div style="font-size:2.5rem;margin-bottom:0.75rem;">💰</div>
        <div style="font-size:1rem;">No token usage data yet.</div>
        <div style="font-size:0.85rem;margin-top:0.5rem;">
            Start a conversation in the Chat page to see cost analytics here.
        </div>
    </div>
    """, unsafe_allow_html=True)

st.markdown("---")

# ---------------------------------------------------------------------------
# Pricing Reference
# ---------------------------------------------------------------------------
st.markdown("#### 📋 Pricing Reference")
pricing_data = {
    "Model": ["llama-3.3-70b-versatile (Current)", "llama-3.1-8b-instant", "mixtral-8x7b-32768"],
    "Input (per 1M tokens)": ["$0.59", "$0.05", "$0.24"],
    "Output (per 1M tokens)": ["$0.79", "$0.08", "$0.24"],
    "Context Window": ["128K tokens", "128K tokens", "32K tokens"],
}
st.dataframe(pd.DataFrame(pricing_data), use_container_width=True, hide_index=True)

# ---------------------------------------------------------------------------
# Sidebar — Pricing tips
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("""
    #### 💡 Cost Optimization Tips
    
    - **Use caching**: Identical prompts can be cached.
    - **Limit history**: Shorter conversation history = fewer input tokens.
    - **Structured prompts**: Clear, concise prompts waste fewer tokens.
    - **Tool count**: Fewer registered tools = smaller tool schema in every message.
    
    ---
    
    **Pricing source:** [Groq Pricing](https://console.groq.com/docs/openai)
    """)
