"""
src/application/agent/tool_registry.py

Dynamic Tool Registry
----------------------
The ToolRegistry is responsible for dynamic tool discovery — tools are NEVER
hardcoded in the agent. At initialization time, the registry queries all
connected MCP servers, builds a unified tool list, and makes it available
to the AgentLoop as OpenAI-compatible tool schemas.

Key feature: Plug-and-Play
  If you add a new MCPServerConfig to the client manager, the registry
  automatically picks up its tools on next initialization. Zero agent changes.

The registry also provides the reverse mapping (tool_name → server_id) which
is used by the AgentLoop to route tool call results back to the right MCP.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from src.application.agent.llm_client import mcp_tool_to_openai
from src.infrastructure.mcp.client_manager import DiscoveredTool, MCPClientManager

logger = logging.getLogger(__name__)


class ToolRegistry:
    """
    Maintains the canonical list of available MCP tools in OpenAI format.

    Built once at startup from MCPClientManager.list_all_tools().
    Can be rebuilt via refresh() if servers are hot-reloaded.
    """

    def __init__(self, mcp_manager: MCPClientManager) -> None:
        self._manager = mcp_manager
        self._discovered_tools: List[DiscoveredTool] = []
        self._openai_tools: List[Dict[str, Any]] = []
        self._tool_server_map: Dict[str, str] = {}  # tool_name → server_id

    def build(self) -> None:
        """
        Query the MCP client manager for all available tools and build the
        OpenAI-compatible tool list.

        Called once after MCPClientManager.initialize() completes.
        """
        self._discovered_tools = self._manager.list_all_tools()
        self._openai_tools = []
        self._tool_server_map = {}

        for dt in self._discovered_tools:
            openai_tool = mcp_tool_to_openai(dt)
            self._openai_tools.append(openai_tool)
            self._tool_server_map[dt.name] = dt.server_id
            logger.debug(
                "Registered tool '%s' from server '%s'",
                dt.name, dt.server_id
            )

        logger.info(
            "ToolRegistry built: %d tools from %d servers.",
            len(self._openai_tools),
            len(set(self._tool_server_map.values())),
        )

    def get_openai_tools(self) -> List[Dict[str, Any]]:
        """Return the full list of tools in OpenAI API format."""
        return list(self._openai_tools)

    def get_server_id(self, tool_name: str) -> Optional[str]:
        """Look up which MCP server handles a given tool name."""
        return self._tool_server_map.get(tool_name)

    def get_tool_names(self) -> List[str]:
        """Return all registered tool names."""
        return list(self._tool_server_map.keys())

    def has_tool(self, tool_name: str) -> bool:
        """True if the tool is registered."""
        return tool_name in self._tool_server_map

    def get_discovered_tools(self) -> List[DiscoveredTool]:
        """Return the raw DiscoveredTool objects (used by the dashboard)."""
        return list(self._discovered_tools)

    def refresh(self) -> None:
        """Rebuild the registry from the current MCP manager state."""
        logger.info("ToolRegistry: refreshing tool list...")
        self.build()

    def describe(self) -> str:
        """Return a human-readable summary of registered tools."""
        lines = [f"ToolRegistry ({len(self._openai_tools)} tools):"]
        for dt in self._discovered_tools:
            lines.append(f"  [{dt.server_id}] {dt.name}: {dt.description[:60]}...")
        return "\n".join(lines)
