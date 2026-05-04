# SETUP.md — Guarded AI Agent Setup Guide

## Prerequisites

| Requirement | Minimum Version | Notes |
|---|---|---|
| Python | 3.11+ | Required for `asyncio` features used |
| pip | 23+ | For dependency installation |
| Node.js (optional) | 18+ | Only needed for the official SQLite MCP via `npx` |
| Groq API Key | — | Free key from https://console.groq.com/ |

---

## Step 1: Clone and Navigate

```bash
# Navigate to the project directory
cd c:\Users\aahan\Desktop\AIQ-SWE-Task
```

---

## Step 2: Install Dependencies

```bash
pip install -r requirements.txt
```

This installs:
- `fastapi` + `uvicorn` — API server
- `openai` — OpenAI-compatible client (used to call Groq)
- `mcp` — Model Context Protocol SDK
- `sqlalchemy` + `aiosqlite` — Database
- `streamlit` — Dashboard
- `plotly` + `pandas` — Charts
- `httpx` — HTTP client (dashboard → API)
- `cachetools` — Policy Engine cache
- `tenacity` — Retry logic

---

## Step 3: Configure Environment Variables

```bash
# Copy the template
cp .env.example .env
```

Open `.env` and fill in your values:

```env
# REQUIRED: Your free Groq API key
GROQ_API_KEY=gsk_...

# Optional: Customize these as needed
LLM_MODEL=llama-3.3-70b-versatile
LLM_MAX_TOKENS=8192
API_HOST=0.0.0.0
API_PORT=8000
DATABASE_URL=sqlite+aiosqlite:///./data/guarded_agent.db
POLICY_CACHE_TTL=1
APPROVAL_TIMEOUT_SECONDS=300
ENABLE_LLM_INJECTION_CHECK=false
```

### Getting a Groq API Key (Free)

1. Go to [https://console.groq.com/](https://console.groq.com/)
2. Sign in or create a free account
3. Navigate to **API Keys** → **Create API Key**
4. Copy the key (starts with `gsk_`)
5. Paste it in your `.env` file

---

## Step 4: Create the Data Directory

The SQLite database is auto-created on first startup, but the directory must exist:

```bash
# Windows
mkdir data

# macOS/Linux
mkdir -p data
```

---

## Step 5: (Optional) Configure the Official SQLite MCP Server

The system connects to the official `mcp-server-sqlite` for database tool capabilities. 
It's optional — the agent will work fine with just the custom Cloud Provisioner MCP.

### Option A: Using `uvx` (Recommended — no install required)

`uvx` runs Python tools in temporary environments. If you have `uv` installed:

```bash
# Test it works
uvx mcp-server-sqlite --help

# If uv is not installed:
pip install uv
```

The `.env` default is configured for `uvx`:
```env
SQLITE_MCP_COMMAND=uvx
SQLITE_MCP_ARGS=mcp-server-sqlite --db-path ./data/mcp_sqlite.db
```

### Option B: Using Node.js / npx

```bash
# Install globally
npm install -g @modelcontextprotocol/server-sqlite

# Update .env to use:
SQLITE_MCP_COMMAND=npx
SQLITE_MCP_ARGS=-y @modelcontextprotocol/server-sqlite --db-path ./data/mcp_sqlite.db
```

> **Note:** If the SQLite MCP fails to start (e.g., `uvx` is not installed), 
> the system will log an error but continue running with just the Cloud Provisioner MCP.
> The agent will still be fully functional.

---

## Step 6: Running the System

The system has two components that run simultaneously in separate terminals.

### Terminal 1: FastAPI Backend

```bash
# Activate venv if not already active
venv\Scripts\activate  # Windows

# Start the API server
uvicorn src.interfaces.api.main:app --reload --host 0.0.0.0 --port 8000
```

**What happens on startup:**
1. SQLite database is created at `data/guarded_agent.db`
2. Default guardrail rules are seeded (if DB is empty)
3. MCP servers are launched and connected:
   - `cloud_provisioner` (Python subprocess) — Cloud Infrastructure Provisioner
   - `sqlite` (uvx/npx subprocess) — Official SQLite MCP
4. Tools are dynamically discovered from both servers
5. API is ready at `http://localhost:8000`

**Verify it's running:**
```bash
curl http://localhost:8000/health
# → {"status": "ok", "mcp_servers": [...], "tools_discovered": 10, "llm_ready": true}
```

**View API docs:**
- Swagger UI: [http://localhost:8000/docs](http://localhost:8000/docs)
- ReDoc: [http://localhost:8000/redoc](http://localhost:8000/redoc)

### Terminal 2: Streamlit Dashboard

```bash
# Activate venv
venv\Scripts\activate  # Windows

# Start the dashboard
streamlit run src/interfaces/dashboard/app.py
```

The dashboard opens automatically at [http://localhost:8501](http://localhost:8501).

---

## Step 8: Verify Everything Works

1. **Open the dashboard**: [http://localhost:8501](http://localhost:8501)
2. **Check API status**: The sidebar shows a green "API CONNECTED" badge
3. **Go to Chat page**: Try "List all running cloud instances"
4. **Check the execution trace**: You should see `list_instances` → `✅ ALLOWED` → result
5. **Go to Policies**: You should see 4 default guardrail rules already seeded
6. **Test a block**: Ask the agent "Delete the S3 bucket 'prod-backups-encrypted'"
   - The Policy Engine should block it with `🚫 BLOCKED`
7. **Test approval**: Ask "Provision a new server called 'test-server' in us-east-1"
   - The agent should pause and show a pending request
   - Go to the Approvals page and approve/reject it

---

## Troubleshooting

| Problem | Solution |
|---|---|
| `GROQ_API_KEY not set` | Add key to `.env` file |
| `Cannot connect to API` | Start the backend first in Terminal 1 |
| `MCP server 'sqlite' failed` | Install `uvx` or set `SQLITE_MCP_COMMAND=false` to skip |
| `ModuleNotFoundError` | Run `pip install -r requirements.txt` in your venv |
| `data/ directory missing` | Run `mkdir data` from the project root |
| Agent responds but no tools appear | Check that MCP servers started successfully in Terminal 1 logs |
| Approvals page shows nothing | Use the Chat page first to trigger a tool that needs approval |

---

## Environment Variables Reference

| Variable | Default | Description |
|---|---|---|
| `GROQ_API_KEY` | — | **Required.** Your free Groq API key |
| `LLM_MODEL` | `llama-3.3-70b-versatile` | Groq model to use |
| `LLM_MAX_TOKENS` | `8192` | Max completion tokens |
| `API_HOST` | `0.0.0.0` | FastAPI bind host |
| `API_PORT` | `8000` | FastAPI bind port |
| `DATABASE_URL` | `sqlite+aiosqlite:///./data/guarded_agent.db` | SQLAlchemy DB URL |
| `POLICY_CACHE_TTL` | `1` | Policy cache TTL in seconds |
| `APPROVAL_TIMEOUT_SECONDS` | `300` | Auto-reject approval after N seconds |
| `ENABLE_LLM_INJECTION_CHECK` | `false` | Enable secondary LLM injection scan |
| `SQLITE_MCP_COMMAND` | `uvx` | Command to launch SQLite MCP |
| `SQLITE_MCP_ARGS` | `mcp-server-sqlite --db-path ./data/mcp_sqlite.db` | Args for SQLite MCP |
| `SQL_ECHO` | `false` | Log all SQL queries (development) |
