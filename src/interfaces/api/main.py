"""
src/interfaces/api/main.py

FastAPI Application Entry Point
================================
Wires together all infrastructure components at startup and tears them
down cleanly at shutdown. This is the composition root for the backend.

Startup sequence:
  1. Load .env file
  2. Run database migrations (create tables if needed)
  3. Seed default guardrail rules if DB is empty
  4. Initialize MCP client manager → connects to all configured MCP servers
  5. Build tool registry from discovered tools
  6. Construct the dependency graph: LLMClient → AgentLoop → ConversationService
  7. Attach all service instances to app.state for router injection

Shutdown:
  1. Gracefully close all MCP server connections
"""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

import dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import sys
import asyncio
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

# Load environment variables from .env file at import time
dotenv.load_dotenv()

# Configure structured logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Application Lifespan
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    FastAPI lifespan context manager.
    Everything before `yield` runs at startup; everything after runs at shutdown.
    """
    logger.info("=" * 60)
    logger.info("Guarded AI Agent — Starting up")
    logger.info("=" * 60)

    # 1. Database migrations
    from src.infrastructure.database.migrations import run_migrations, seed_default_rules
    await run_migrations()
    await seed_default_rules()

    # 2. MCP Client Manager
    from src.infrastructure.mcp.client_manager import (
        MCPClientManager,
        build_server_configs_from_env,
    )
    server_configs = build_server_configs_from_env()
    mcp_manager = MCPClientManager(server_configs)
    await mcp_manager.initialize()

    # 3. Tool Registry (dynamic discovery — NO hardcoding)
    from src.application.agent.tool_registry import ToolRegistry
    tool_registry = ToolRegistry(mcp_manager)
    tool_registry.build()
    logger.info(tool_registry.describe())

    # 4. LLM Client
    from src.application.agent.llm_client import LLMClient
    try:
        llm_client = LLMClient()
    except ValueError as exc:
        logger.error("LLM Client initialization failed: %s", exc)
        logger.warning("Agent will be unavailable until GROQ_API_KEY is set.")
        llm_client = None

    # 5. Policy Engine
    from src.application.policy_engine.engine import PolicyEngine
    from src.infrastructure.database.engine import AsyncSessionLocal
    policy_engine = PolicyEngine(session_factory=AsyncSessionLocal)

    # 6. Agent Loop + Conversation Service
    if llm_client:
        from src.application.agent.agent_loop import AgentLoop
        from src.application.services.conversation_service import ConversationService

        # Create a stateless audit log adapter that opens a fresh session per operation.
        # This is needed because AgentLoop.run() may span many seconds (awaiting approvals)
        # and a single long-lived session would hold DB locks and risk DetachedInstanceErrors.
        class _SessionBoundAuditRepo:
            """
            Adapter that opens a fresh async session for each audit log operation.
            This allows the AgentLoop to call audit methods over an indefinite time span
            without holding a database connection open.
            """
            from src.infrastructure.database.engine import AsyncSessionLocal as _sf
            from src.infrastructure.repositories.sql_audit_log_repository import SqlAuditLogRepository as _R

            async def append(self, entry):
                async with self._sf() as s:
                    repo = self._R(s)
                    result = await repo.append(entry)
                    await s.commit()
                    return result

            async def update_decision(self, entry_id, decision, execution_result=None, execution_error=None):
                async with self._sf() as s:
                    repo = self._R(s)
                    result = await repo.update_decision(entry_id, decision, execution_result, execution_error)
                    await s.commit()
                    return result

            async def save_token_usage(self, usage):
                async with self._sf() as s:
                    repo = self._R(s)
                    result = await repo.save_token_usage(usage)
                    await s.commit()
                    return result

            async def create_pending_approval(self, **kwargs):
                async with self._sf() as s:
                    repo = self._R(s)
                    result = await repo.create_pending_approval(**kwargs)
                    await s.commit()
                    return result

            async def expire_approval(self, approval_id):
                async with self._sf() as s:
                    repo = self._R(s)
                    result = await repo.expire_approval(approval_id)
                    await s.commit()
                    return result

        audit_repo = _SessionBoundAuditRepo()

        agent_loop = AgentLoop(
            llm_client=llm_client,
            tool_registry=tool_registry,
            mcp_manager=mcp_manager,
            policy_engine=policy_engine,
            audit_log_repo=audit_repo,
        )
        conversation_service = ConversationService(agent_loop)
    else:
        agent_loop = None
        conversation_service = None

    # 7. Attach to app.state for dependency injection in routers
    app.state.mcp_manager = mcp_manager
    app.state.tool_registry = tool_registry
    app.state.llm_client = llm_client
    app.state.policy_engine = policy_engine
    app.state.agent_loop = agent_loop
    app.state.conversation_service = conversation_service

    logger.info("Startup complete. API is ready.")
    logger.info("=" * 60)

    yield  # Application runs here

    # --- Shutdown ---
    logger.info("Shutting down Guarded AI Agent...")
    await mcp_manager.shutdown()
    logger.info("Shutdown complete.")


# ---------------------------------------------------------------------------
# FastAPI App
# ---------------------------------------------------------------------------

app = FastAPI(
    title="Guarded AI Agent API",
    description=(
        "Enterprise-grade AI Agent with real-time policy guardrails, "
        "human-in-the-loop approvals, and full audit logging."
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# CORS: allow Streamlit dashboard (running on :8501) to call the API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8501", "http://127.0.0.1:8501", "*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Include Routers
# ---------------------------------------------------------------------------

from src.interfaces.api.routers.agent import router as agent_router
from src.interfaces.api.routers.policies import router as policies_router
from src.interfaces.api.routers.approvals import router as approvals_router
from src.interfaces.api.routers.telemetry import router as telemetry_router
from src.interfaces.api.routers.servers import router as servers_router

app.include_router(agent_router)
app.include_router(policies_router)
app.include_router(approvals_router)
app.include_router(telemetry_router)
app.include_router(servers_router)


@app.get("/health", tags=["Health"])
async def health():
    """Health check endpoint."""
    return {
        "status": "ok",
        "mcp_servers": (
            app.state.mcp_manager.connected_servers
            if hasattr(app.state, "mcp_manager")
            else []
        ),
        "tools_discovered": (
            len(app.state.tool_registry.get_openai_tools())  # returns OpenAI-format tools
            if hasattr(app.state, "tool_registry")
            else 0
        ),
        "llm_ready": app.state.llm_client is not None if hasattr(app.state, "llm_client") else False,
    }
