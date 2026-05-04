"""
src/infrastructure/mcp/client_manager.py

MCP Client Manager
-------------------
Manages connections to N MCP servers and provides a unified interface for:
  1. Tool discovery (list_all_tools) — queried at startup, NOT hardcoded.
  2. Tool execution (call_tool) — routed to the correct server by tool name.

Architecture note:
  - Each MCP server connection is wrapped in a long-lived session context.
  - The manager maintains a mapping of {tool_name → server_id} built at startup.
  - If a new MCP server is added to the config, the manager automatically
    discovers its tools on the next `initialize()` call — zero agent-side changes.

MCP Transport:
  - stdio servers: launched as subprocesses; communication via stdin/stdout.
  - SSE servers: connected via HTTP Server-Sent Events (remote MCP servers).
  - This file handles both, abstracted behind a uniform interface.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import Tool

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# MCP Server Configuration
# ---------------------------------------------------------------------------

@dataclass
class MCPServerConfig:
    """
    Describes how to connect to a single MCP server.

    For stdio servers: `command` and `args` are used to launch a subprocess.
    For SSE servers: `sse_url` is the endpoint (SSE transport not yet supported
    in all SDK versions; stdio is used for both servers in the default setup).
    """
    server_id: str
    """Unique identifier used for routing (e.g., 'sqlite', 'cloud_provisioner')."""

    display_name: str
    """Human-readable name for the UI."""

    transport: str = "stdio"
    """'stdio' or 'sse'"""

    # stdio fields
    command: str = ""
    args: List[str] = field(default_factory=list)
    env: Dict[str, str] = field(default_factory=dict)

    # sse fields
    sse_url: str = ""


@dataclass
class DiscoveredTool:
    """A tool discovered from an MCP server, enriched with routing metadata."""
    tool: Tool
    """The raw MCP Tool object (name, description, inputSchema)."""

    server_id: str
    """Which server hosts this tool."""

    display_name: str
    """Human-readable server name."""

    @property
    def name(self) -> str:
        return self.tool.name

    @property
    def description(self) -> str:
        return self.tool.description or ""

    @property
    def input_schema(self) -> dict:
        if hasattr(self.tool, 'inputSchema'):
            schema = self.tool.inputSchema
            if hasattr(schema, 'model_dump'):
                return schema.model_dump()
            if isinstance(schema, dict):
                return schema
        return {"type": "object", "properties": {}}


# ---------------------------------------------------------------------------
# MCPClientManager
# ---------------------------------------------------------------------------

class MCPClientManager:
    """
    Manages the lifecycle of connections to multiple MCP servers.

    The manager holds references to active ClientSession objects and
    routes tool calls based on a pre-built tool→server index.

    Thread safety: All operations are async and should be called from the
    same event loop. The manager is designed to be a singleton held by the
    FastAPI app lifespan context.
    """

    def __init__(self, server_configs: List[MCPServerConfig]) -> None:
        self._configs = server_configs
        self._sessions: Dict[str, ClientSession] = {}
        self._tool_index: Dict[str, str] = {}  # tool_name → server_id
        self._discovered_tools: List[DiscoveredTool] = []
        self._exit_stacks: Dict[str, Any] = {}
        self._initialized = False

    async def initialize(self) -> None:
        """
        Connect to all configured MCP servers and perform tool discovery.
        Called once during FastAPI lifespan startup.
        """
        logger.info("Initializing MCP client manager with %d servers...", len(self._configs))
        for config in self._configs:
            try:
                await self._connect_server(config)
            except Exception as exc:
                logger.error(
                    "Failed to connect to MCP server '%s': %s",
                    config.server_id, exc
                )
                # Non-fatal: agent continues with remaining servers
        self._initialized = True
        logger.info(
            "MCP initialization complete. Discovered %d tools across %d servers.",
            len(self._discovered_tools),
            len(self._sessions),
        )

    async def add_server(self, config: MCPServerConfig) -> None:
        """Dynamically add and connect a new server at runtime."""
        self._configs.append(config)
        await self._connect_server(config)
        logger.info("Successfully added dynamic server: %s", config.server_id)

    async def _connect_server(self, config: MCPServerConfig) -> None:
        """Connect to a single MCP server and discover its tools."""
        if config.transport == "stdio":
            await self._connect_stdio(config)
        else:
            raise ValueError(f"Unsupported transport: {config.transport}")

    async def _connect_stdio(self, config: MCPServerConfig) -> None:
        """
        Launch a stdio MCP server subprocess and establish a ClientSession.
        The session is kept alive for the application lifetime.
        """
        params = StdioServerParameters(
            command=config.command,
            args=config.args,
            env={**os.environ, **config.env},
        )

        # We use an asynccontextmanager stack to keep the session alive
        from contextlib import AsyncExitStack
        stack = AsyncExitStack()
        self._exit_stacks[config.server_id] = stack

        stdio_transport = await stack.enter_async_context(stdio_client(params))
        read_stream, write_stream = stdio_transport

        session = await stack.enter_async_context(
            ClientSession(read_stream, write_stream)
        )
        await session.initialize()
        self._sessions[config.server_id] = session

        # Discover tools from this server
        tools_response = await session.list_tools()
        for tool in tools_response.tools:
            discovered = DiscoveredTool(
                tool=tool,
                server_id=config.server_id,
                display_name=config.display_name,
            )
            self._discovered_tools.append(discovered)

            # Register in the routing index (first server wins on collision)
            if tool.name not in self._tool_index:
                self._tool_index[tool.name] = config.server_id
                logger.debug(
                    "Discovered tool: '%s' on server '%s'",
                    tool.name, config.server_id
                )
            else:
                logger.warning(
                    "Tool name collision: '%s' already registered from server '%s'. "
                    "Server '%s' tool ignored.",
                    tool.name, self._tool_index[tool.name], config.server_id
                )

    def list_all_tools(self) -> List[DiscoveredTool]:
        """Return all tools discovered across all connected servers."""
        return list(self._discovered_tools)

    def get_server_id_for_tool(self, tool_name: str) -> Optional[str]:
        """Look up which server hosts a given tool."""
        return self._tool_index.get(tool_name)

    async def call_tool(
        self,
        tool_name: str,
        arguments: Dict[str, Any],
    ) -> Any:
        """
        Execute a tool call on the appropriate MCP server.

        Returns the raw MCP tool result on success.
        Raises ValueError if the tool is not found.
        Raises RuntimeError if the server is not connected.
        Wraps all MCP transport errors so the caller receives structured
        error information rather than raw subprocess exceptions.
        """
        server_id = self._tool_index.get(tool_name)
        if server_id is None:
            raise ValueError(
                f"Tool '{tool_name}' not found in any connected MCP server. "
                f"Available tools: {list(self._tool_index.keys())}"
            )

        session = self._sessions.get(server_id)
        if session is None:
            raise RuntimeError(
                f"Server '{server_id}' is not connected. "
                "It may have crashed or failed to initialize."
            )

        logger.debug("Calling tool '%s' on server '%s'", tool_name, server_id)
        try:
            result = await session.call_tool(tool_name, arguments=arguments)
            return result
        except Exception as exc:
            # Wrap transport / subprocess errors into a structured response
            logger.error(
                "MCP tool call failed: tool='%s' server='%s' error=%s",
                tool_name, server_id, exc
            )
            raise RuntimeError(
                f"MCP tool '{tool_name}' on server '{server_id}' failed: {exc}"
            ) from exc

    async def shutdown(self) -> None:
        """Clean up all server connections gracefully."""
        logger.info("Shutting down MCP client manager...")
        for server_id, stack in self._exit_stacks.items():
            try:
                await stack.aclose()
                logger.debug("Closed MCP connection to '%s'", server_id)
            except Exception as exc:
                logger.error("Error closing MCP connection '%s': %s", server_id, exc)
        self._sessions.clear()
        self._exit_stacks.clear()

    @property
    def connected_servers(self) -> List[str]:
        return list(self._sessions.keys())

    @property
    def is_initialized(self) -> bool:
        return self._initialized


# ---------------------------------------------------------------------------
# Factory: Build server configs from environment
# ---------------------------------------------------------------------------

def build_server_configs_from_env() -> List[MCPServerConfig]:
    """
    Read MCP server configuration from environment variables.
    Returns the list of configured servers.

    This factory is the single place that reads env vars for MCP — keeping
    the MCPClientManager itself environment-agnostic.
    """
    configs = []

    # --- Custom Cloud Provisioner MCP (always included) ---
    # Runs as a local Python stdio server
    configs.append(MCPServerConfig(
        server_id="cloud_provisioner",
        display_name="Cloud Infrastructure Provisioner",
        transport="stdio",
        command="python",
        args=["-m", "src.mcp_servers.cloud_provisioner.server"],
    ))

    # --- Official SQLite MCP (optional, requires uvx / npm install) ---
    sqlite_cmd = os.getenv("SQLITE_MCP_COMMAND", "uvx")
    sqlite_args_str = os.getenv(
        "SQLITE_MCP_ARGS",
        "mcp-server-sqlite --db-path ./data/mcp_sqlite.db"
    )
    sqlite_args = sqlite_args_str.split()

    configs.append(MCPServerConfig(
        server_id="sqlite",
        display_name="SQLite MCP Server",
        transport="stdio",
        command=sqlite_cmd,
        args=sqlite_args,
    ))

    # --- Read from mcp_servers.json if it exists ---
    servers_file = "mcp_servers.json"
    if os.path.exists(servers_file):
        try:
            with open(servers_file, "r") as f:
                data = json.load(f)
                for srv in data.get("mcpServers", {}).items():
                    srv_id, srv_config = srv
                    # Skip if already exists (e.g. sqlite from env vars)
                    if any(c.server_id == srv_id for c in configs):
                        continue
                    configs.append(MCPServerConfig(
                        server_id=srv_id,
                        display_name=srv_id.replace("_", " ").title(),
                        transport="stdio",
                        command=srv_config.get("command", ""),
                        args=srv_config.get("args", []),
                        env=srv_config.get("env", {}),
                    ))
        except Exception as exc:
            logger.error("Failed to read mcp_servers.json: %s", exc)

    return configs
