# 🛡️ Guarded AI Agent

> **Frictionless Security for Autonomous Agents** — An enterprise-grade system that ensures LLMs operate within strict, deterministic business and security boundaries using the Model Context Protocol (MCP).

---

## 🎯 Value Proposition

Modern AI agents are powerful but non-deterministic. They can be manipulated, can hallucinate permissions, and have no inherent concept of business rules or security policies. **Guarded AI Agent** solves this by inserting a hard, programmable policy layer between the LLM's "brain" and the tools it can actually execute.

| Without Guarded AI Agent | With Guarded AI Agent |
|---|---|
| Agent can call any tool freely | Every tool call is intercepted + evaluated |
| No audit trail | Complete, immutable audit log |
| Rule changes require redeploy | Instant propagation (< 1 second) |
| No human oversight | Human approval queue for sensitive actions |
| Prompt injection undetected | Two-layer injection defense |

---

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         GUARDED AI AGENT SYSTEM                             │
│                                                                             │
│  ┌──────────────┐    ┌─────────────────────────────────────────────────┐   │
│  │  STREAMLIT   │    │                  FASTAPI BACKEND                 │   │
│  │  DASHBOARD   │◄──►│                                                  │   │
│  │              │    │  ┌─────────────┐    ┌─────────────────────────┐ │   │
│  │  • Chat      │    │  │  AGENT LOOP │    │    POLICY ENGINE        │ │   │
│  │  • Policies  │    │  │             │    │  ┌───────────────────┐  │ │   │
│  │  • Approvals │    │  │  LLM        │───►│  │ 1. Injection Check│  │ │   │
│  │  • Audit Log │    │  │  (LLM)      │    │  │ 2. BLOCK rules    │  │ │   │
│  │  • Costs     │    │  │             │    │  │ 3. VALIDATION     │  │ │   │
│  └──────────────┘    │  │  Tool-Use   │    │  │ 4. HUMAN APPROVAL │  │ │   │
│                       │  │  Loop       │    │  └───────────────────┘  │ │   │
│                       │  └──────┬──────┘    └─────────────────────────┘ │   │
│                       │         │                       │                 │   │
│                       │    Tool Call              ALLOW/BLOCK/PENDING     │   │
│                       │    Requested                    │                 │   │
│                       │         │                       ▼                 │   │
│                       │         └──────────► POLICY EVALUATION            │   │
│                       │                            │                      │   │
│                       │              ┌─────────────┼──────────────┐       │   │
│                       │              ▼             ▼              ▼       │   │
│                       │           ALLOWED       BLOCKED      PENDING      │   │
│                       │              │             │              │        │   │
│                       │              ▼             ▼              ▼       │   │
│                       │      MCP TRANSPORT    Return error   Wait for     │   │
│                       │              │        to LLM        Admin OK      │   │
│                       │    ┌─────────┴──────────────────────────────┐    │   │
│                       │    │           MCP CLIENT MANAGER            │    │   │
│                       │    │  ┌──────────────┐  ┌───────────────┐   │    │   │
│                       │    │  │ Cloud MCP    │  │  SQLite MCP   │   │    │   │
│                       │    │  │ (Custom)     │  │  (Official)   │   │    │   │
│                       │    │  │ • list_inst. │  │  • read_query │   │    │   │
│                       │    │  │ • provision  │  │  • write_query│   │    │   │
│                       │    │  │ • del_bucket │  │  • list_tables│   │    │   │
│                       │    │  │ • billing    │  │  ...          │   │    │   │
│                       │    │  └──────────────┘  └───────────────┘   │    │   │
│                       │    └─────────────────────────────────────────┘    │   │
│                       │                                                    │   │
│                       │    ┌─────────────────────────────────────────┐    │   │
│                       │    │            SQLITE DATABASE               │    │   │
│                       │    │  • policy_rules  • audit_log             │    │   │
│                       │    │  • token_usage   • pending_approvals     │    │   │
│                       │    └─────────────────────────────────────────┘    │   │
│                       └────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Data Flow: Tool-Use Loop

```
User Message
     │
     ▼
LLM (llama-3.3-70b-versatile)
     │  "I want to call provision_server"
     ▼
PolicyEngine.evaluate(tool_name, args)
     │
     ├── Injection check: scan args for manipulation patterns
     ├── BLOCK rules (priority 1): deny if matched
     ├── INPUT_VALIDATION rules (priority 2): validate args
     ├── HUMAN_APPROVAL rules (priority 3): pause + notify
     └── Default: ALLOW
          │
     ┌────┴────┐
     │         │
  ALLOWED   NOT ALLOWED
     │         │
     ▼         ▼
MCPClientManager  Return structured
.call_tool()      rejection to LLM
     │
     ▼
Tool result → back to LLM
     │
LLM generates final response
     │
     ▼
User sees response + admin sees full trace
```

---

## ✨ Features

### 🤖 AI Agent
- **Dynamic Tool Discovery**: Tool lists are never hardcoded. The agent queries MCP servers at startup and maps them automatically.
- **Multi-Server Routing**: Simultaneously connected to the official SQLite MCP and the custom Cloud Provisioner MCP.
- **Graceful Error Recovery**: MCP crashes, network errors, and approval timeouts are caught and fed back to the LLM as structured messages.
- **Infinite Loop Guard**: Maximum 20 tool iterations per turn.

### 🛡️ Policy Engine
- **Three Rule Types**: BLOCK (deny), HUMAN_APPROVAL (pause), INPUT_VALIDATION (check args).
- **Priority Ordering**: BLOCK > VALIDATION > APPROVAL — most restrictive wins.
- **Instant Propagation**: 1-second TTL cache. Rule changes in the dashboard take effect on the very next tool call.
- **Conflict Resolution**: Deterministic priority ordering + first-match within each type.

### 🔒 Security
- **Prompt Injection Defense**: Heuristic pattern library + optional secondary LLM verification.
- **Audit Trail**: Immutable SQLite log of every tool call decision.

### 📊 Admin Dashboard
- **Live Chat**: See tool calls, policy decisions, and agent responses in real time.
- **Policy CRUD**: Create/toggle/delete rules without any code changes or restarts.
- **Approval Queue**: Auto-refreshing queue with approve/reject actions.
- **Audit Log**: Filterable table of all events with full context.
- **Cost Dashboard**: Token usage and USD cost tracking with Plotly charts.

---

## 📁 Project Structure

```
src/
├── domain/               # DDD: Pure business logic
│   ├── models/           # PolicyRule, AuditLogEntry, TokenUsage
│   ├── events/           # Domain events (ToolCallBlocked, etc.)
│   └── repositories/     # Abstract repository interfaces (ports)
├── infrastructure/       # DDD: Adapters
│   ├── database/         # SQLAlchemy engine, ORM models, migrations
│   ├── repositories/     # Concrete SQL implementations
│   └── mcp/              # MCP client manager + transport
├── application/          # DDD: Use cases
│   ├── policy_engine/    # THE POLICY ENGINE (engine, validators, injection)
│   ├── agent/            # AgentLoop, ToolRegistry, LLMClient
│   └── services/         # ConversationService, ApprovalService
├── interfaces/           # DDD: Entry points
│   ├── api/              # FastAPI (routers, schemas)
│   └── dashboard/        # Streamlit (pages)
└── mcp_servers/          # Custom MCP server implementations
    └── cloud_provisioner/ # Cloud Infrastructure Provisioner MCP
```

---

## 🚀 Quick Start

See [SETUP.md](./SETUP.md) for full installation and run instructions.

```bash
# 1. Install
pip install -r requirements.txt

# 2. Configure
cp .env.example .env
# Edit .env and add your GROQ_API_KEY

# 3. Run backend
uvicorn src.interfaces.api.main:app --reload

# 4. Run dashboard
streamlit run src/interfaces/dashboard/app.py
```

---

## 📚 Documentation

| File | Contents |
|---|---|
| [SETUP.md](./SETUP.md) | Installation, configuration, running |
| [DEV.md](./DEV.md) | Technical architecture, DDD layout, data flows |
| [QNA.md](./QNA.md) | Edge case Q&A (crashes, conflicts, timeouts) |
