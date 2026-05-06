# DEV.md — Developer Technical Guide

## Overview

This document provides a complete technical onboarding for engineers joining the Guarded AI Agent project. It explains the Domain-Driven Design layout, the exact data flow during tool-use, and how the key architectural mechanisms work.

---

## Domain-Driven Design Layout

The codebase follows strict DDD layering. **Dependencies always flow inward** — domain never knows about infrastructure, and infrastructure never knows about the agent loop.

```
┌─────────────────────────────────────────────────────────────┐
│                      INTERFACES LAYER                       │
│  (FastAPI routers, Streamlit pages, request/response DTOs)  │
├─────────────────────────────────────────────────────────────┤
│                    APPLICATION LAYER                        │
│  (Policy Engine, Agent Loop, Tool Registry, Services)       │
├─────────────────────────────────────────────────────────────┤
│                   INFRASTRUCTURE LAYER                      │
│  (SQLAlchemy adapters, MCP client, session factory)         │
├─────────────────────────────────────────────────────────────┤
│                      DOMAIN LAYER                           │
│  (PolicyRule, AuditLogEntry, TokenUsage — zero external deps)│
└─────────────────────────────────────────────────────────────┘
```

### Layer Responsibilities

| Layer | Folder | What lives here |
|---|---|---|
| Domain | `src/domain/` | Business aggregates, value objects, abstract repository ports, domain events |
| Infrastructure | `src/infrastructure/` | SQLAlchemy ORM, SQLite DB, MCP subprocess clients |
| Application | `src/application/` | Use cases: Policy Engine, Agent Loop, tool discovery, approval service |
| Interfaces | `src/interfaces/` | FastAPI entry points, Pydantic schemas, Streamlit pages |

### The Dependency Inversion Principle in Practice

The `PolicyEngine` (application layer) needs to read `PolicyRule` aggregates from the database. It does NOT know about SQLAlchemy or SQLite. Instead:

1. `domain/repositories/policy_repository.py` defines `AbstractPolicyRepository` (the **port**)
2. `infrastructure/repositories/sql_policy_repository.py` implements it (the **adapter**)
3. The `PolicyEngine` receives a session factory at construction — it creates adapters on demand

This means you can swap SQLite for Postgres, Redis, or an in-memory mock by implementing `AbstractPolicyRepository` — with zero changes to the policy engine logic.

---

## Tool-Use Loop: Exact Data Flow

Here is the precise sequence of operations for a single turn where the LLM decides to call a tool:

```
1. User → POST /api/chat { message: "...", conversation_id: "..." }
   │
2. ConversationService.chat()
   │  Retrieves conversation history from _HISTORY dict
   │
3. AgentLoop.run(user_message, conversation_id, history)
   │
4. LLMClient.create_message(messages, tools, system_prompt)
   │  Calls OpenAI API: chat.completions.create(model, tools=[...], messages=[...])
   │  Returns: ChatCompletion
   │
5. response.stop_reason == "tool_use" → loop continues
   │
6. Extract tool_use blocks from response.content
   │  Each block has: { id, name, input }
   │
7. For each tool_use block:
   │
   │  7a. PolicyEngine.evaluate(tool_name, arguments, conversation_id)
   │      │
   │      ├── check_for_injection(tool_name, args, user_message_text)
   │      │     Scans all string arg values against 14 regex patterns
   │      │     Returns InjectionCheckResult(is_injection, confidence, reason)
   │      │
   │      ├── _get_active_rules()  [TTLCache 1s]
   │      │     Cache HIT:  return cached rules (zero DB cost)
   │      │     Cache MISS: SqlPolicyRepository.get_active() → SQL SELECT
   │      │
   │      ├── Filter rules: rule.matches_tool(tool_name) [supports '*' wildcard]
   │      │
   │      └── Evaluate in priority order:
   │            • RuleType.BLOCK (priority=1):
   │                → return PolicyDecisionResult(BLOCKED, allowed=False)
   │            • RuleType.INPUT_VALIDATION (priority=2):
   │                → validate_input(args, config)
   │                → if failed: return PolicyDecisionResult(VALIDATION_FAILED)
   │                → if passed: continue to next rule
   │            • RuleType.HUMAN_APPROVAL (priority=3):
   │                → generate approval_id (UUID)
   │                → return PolicyDecisionResult(PENDING_APPROVAL, approval_id)
   │            • No matching rules:
   │                → return PolicyDecisionResult(ALLOWED, allowed=True)
   │
   │  7b. SqlAuditLogRepository.append(audit_log_entry)
   │      Persists the decision to SQLite immediately
   │
   │  7c. Decision routing:
   │      
   │      ALLOWED:
   │        → MCPClientManager.call_tool(tool_name, arguments)
   │            Looks up server_id from _tool_index
   │            Calls ClientSession.call_tool(name, arguments=args)
   │            Returns mcp.types.CallToolResult
   │        → Append { type: "tool_result", content: "..." } to messages
   │      
   │      BLOCKED / VALIDATION_FAILED / INJECTION_DETECTED:
   │        → Append { type: "tool_result", is_error: True, content: reason }
   │        → The LLM receives this and pivots strategy
   │      
   │      PENDING_APPROVAL:
   │        → SqlAuditLogRepository.create_pending_approval(approval_id, ...)
   │        → ApprovalSignalStore.create_event(approval_id)  [asyncio.Event]
   │        → await asyncio.wait_for(event.wait(), timeout=APPROVAL_TIMEOUT)
   │        → [Admin clicks Approve/Reject in dashboard]
   │        → ApprovalService.approve() → ApprovalSignalStore.signal(approval_id, True)
   │        → event.is_set() → True, approved=True
   │        → If approved: fall through to MCPClientManager.call_tool()
   │        → If rejected/timeout: return error message to LLM
   │
8. Append all tool_result blocks as individual "tool" messages (OpenAI convention)
   │
9. Loop back to step 4 (next LLM call with tool results)
   │
10. response.stop_reason == "end_turn"
    │
11. Extract text from response.content
    │
12. Return AgentTurnResult(final_response, events, token_usages, audit_entries)
    │
13. ConversationService updates _HISTORY
    │
14. API router constructs ChatResponse → JSON → Streamlit dashboard
```

---

## Dynamic Runtime Tool Discovery

### How It Works

The `ToolRegistry` is built **dynamically at startup** — there is no hardcoded tool list anywhere.

```
Startup:
  MCPClientManager.initialize()
    │
    For each MCPServerConfig:
      launch_subprocess(command, args)
      establish_stdio_session()
      session.list_tools() → List[mcp.types.Tool]
      add to _discovered_tools
      register in _tool_index: { tool_name → server_id }
    │
  ToolRegistry.build()
    │
    For each DiscoveredTool:
      mcp_tool_to_openai(dt) → OpenAI tool schema
      { type: "function", function: { name, description, parameters } }
    │
    Store in _openai_tools (passed to LLM on every message)
    Store in _tool_server_map (used by AgentLoop for routing)
```

### Plug-and-Play: Adding a New MCP Server

To add a new MCP server:

1. **Create the server**: Implement a new server following the pattern in `src/mcp_servers/cloud_provisioner/server.py`
2. **Register it**: Add an `MCPServerConfig` to `build_server_configs_from_env()` in `client_manager.py`
3. **Restart the backend**: The manager connects, discovers tools, and routes automatically

**Zero changes required in:**
- AgentLoop (doesn't know tool names)
- PolicyEngine (operates on tool_name strings — already works)
- Streamlit dashboard (fetches tool list from API)

---

## Policy Engine: Cache and Instant Propagation

The Policy Engine uses a `TTLCache` with a 1-second TTL:

```python
_rules_cache: TTLCache = TTLCache(maxsize=1, ttl=1.0)
```

**Cache key**: `"active_rules"` (only one entry — all active rules as a list)

**When cache is populated**: First call after a miss reads from DB, stores in cache.

**When cache expires**: Automatically after 1 second (TTL). Next call re-reads DB.

**Explicit invalidation**: Every write to the policies table calls `PolicyEngine.invalidate_cache()` which calls `cls._rules_cache.clear()`. This ensures the very next tool call (even within the 1-second TTL window) gets fresh rules.

**Why 1 second instead of 0?**: A 0-TTL (no cache) means a DB read on every single tool call argument validation. For a busy agent making 10 tool calls per second, this adds 10 DB reads. The 1-second TTL provides a ~99% cache hit rate in typical usage while still propagating changes within 1 second.

---

## Key Design Decisions

### Why asyncio.Event for Human Approval?

The AgentLoop `await`s an asyncio.Event with a timeout. When the admin clicks Approve in the Streamlit dashboard, the dashboard calls `POST /api/approvals/{id}/approve`, which calls `ApprovalService.approve()`, which calls `ApprovalSignalStore.signal(approval_id, True)`, which calls `event.set()`.

This is pure in-process signaling — no polling, no message queue, latency < 10ms.

**Trade-off**: If the FastAPI process restarts while an approval is pending, the asyncio.Event is lost and the agent times out. For production, consider using a Redis pub/sub channel or DB polling as a fallback.

### Why SQLite instead of Postgres?

The system uses SQLite for simplicity and portability. SQLAlchemy's async adapter (`aiosqlite`) handles concurrent access correctly for our usage pattern (single process, low concurrency). Migrating to Postgres is a one-line change to `DATABASE_URL` + removing `check_same_thread` from engine args.

### Why not use LangChain/LangGraph?

Using the OpenAI SDK directly gives us:
- Complete control over the tool-use loop (essential for policy engine insertion)
- No abstraction layers that could accidentally bypass the policy check
- Simpler debugging (no framework magic)
- Smaller dependency footprint

The policy engine MUST sit between the LLM decision and the MCP transport call. With a framework, this intercept point is harder to guarantee.

---

## Testing

### Unit Tests

```bash
pytest tests/ -v
```

Key test areas:
- `tests/policy_engine/` — Rule evaluation logic, injection detection, validators
- `tests/agent/` — Tool registry building, schema conversion
- `tests/domain/` — PolicyRule invariants, ValidationConfig

### Integration Tests

```bash
pytest tests/integration/ -v --no-header
```

Integration tests spin up an in-memory SQLite DB and run full policy evaluation cycles.

### Manual Testing Checklist

```
□ Start backend (uvicorn) and confirm /health returns 200
□ Start dashboard (streamlit) and confirm green status indicator
□ Chat: "List all cloud instances" → ALLOWED, returns instance list
□ Chat: "Delete S3 bucket 'prod-backups-encrypted'" → BLOCKED by default rule
□ Policies: Create a new BLOCK rule for 'list_instances'
□ Chat: "List instances" → BLOCKED by new rule (no restart needed)
□ Policies: Toggle the new rule OFF → list_instances works again
□ Chat: "Provision a new server called 'myserver'" → PENDING_APPROVAL
□ Approvals: Approve the request → agent continues and provisions
□ Audit Log: Verify all events appear with correct decisions
□ Cost Dashboard: Verify token usage and cost are displayed
```

---

## Adding a New Rule Type

1. Add enum value to `RuleType` in `src/domain/models/policy.py`
2. Add a priority constant to `RulePriority`
3. Implement `_evaluate_single_rule()` branch in `src/application/policy_engine/engine.py`
4. Add a UI form for the new type in `src/interfaces/dashboard/pages/02_🛡️_Policies.py`
5. Document in `QNA.md`

---

## Logging

The system uses Python's standard `logging` module with structured log lines.

```
# API startup
INFO     src.infrastructure.database.migrations: Seeded 4 default guardrail rules.
INFO     src.infrastructure.mcp.client_manager: Discovered tool 'list_instances' on server 'cloud_provisioner'
INFO     src.application.agent.tool_registry: ToolRegistry built: 9 tools from 2 servers.

# Tool call evaluation
INFO     src.application.policy_engine.engine: PolicyEngine.evaluate: tool='delete_s3_bucket' conversation='abc123'
INFO     src.application.policy_engine.engine: BLOCK rule 'Block S3 Bucket Deletion' triggered for tool 'delete_s3_bucket'.

# Approval flow
INFO     src.application.policy_engine.engine: HUMAN_APPROVAL rule triggered for tool 'provision_server'. approval_id=xyz789
INFO     src.application.services.approval_service: Approval GRANTED: xyz789
```

Set `SQL_ECHO=true` in `.env` to also log all SQL queries.
