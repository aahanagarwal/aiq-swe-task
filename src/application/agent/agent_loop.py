"""
src/application/agent/agent_loop.py

The Agent Tool-Use Loop
========================
This is the heart of the Guarded AI Agent — a robust async while loop that:
  1. Sends user messages to the LLM.
  2. Receives the LLM's response.
  3. If the LLM requests a tool call:
     a. Routes it through the PolicyEngine (mandatory).
     b. If ALLOWED: executes via MCPClientManager, feeds result back to the LLM.
     c. If BLOCKED/VALIDATION_FAILED: feeds a structured rejection back so
        the LLM can reason about the denial and pivot its strategy.
     d. If PENDING_APPROVAL: pauses execution, waits for admin decision
        (with configurable timeout), then resumes or cancels.
  4. Continues until the LLM responds with finish_reason="stop" (no more tools).
  5. Returns the final text response and a list of all events in the turn.

Error Recovery:
  - MCP server crash mid-call: Caught, logged, fed back to LLM as error.
    LLM can retry or use a different tool.
  - Approval timeout: Auto-rejected, fed back to LLM with timeout message.
  - LLM API error: Retried via tenacity (in llm_client.py), then propagated.
  - Infinite loop guard: Max 20 tool call iterations per conversation turn.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Dict, List, Optional

from src.application.agent.llm_client import LLMClient
from src.application.agent.tool_registry import ToolRegistry
from src.application.policy_engine.engine import PolicyDecisionResult, PolicyEngine
from src.domain.models.audit_log import AuditLogEntry, PolicyDecision
from src.domain.models.token_usage import TokenUsage
from src.infrastructure.mcp.client_manager import MCPClientManager

logger = logging.getLogger(__name__)

# Safety guard: maximum number of tool calls per conversation turn
MAX_TOOL_ITERATIONS = 20

# Human approval timeout (seconds)
APPROVAL_TIMEOUT = int(os.getenv("APPROVAL_TIMEOUT_SECONDS", "300"))

# System prompt injected into every conversation
SYSTEM_PROMPT = """You are a helpful cloud infrastructure assistant.
You manage resources via tools. Some actions require approval or may be blocked by policy.

RULES:
1. Include a concise summary of tool results in your final response.
2. If a tool call is blocked, explain why and offer alternatives.
3. If approval is required, inform the user you are waiting for an admin.
4. If validation fails, correct your arguments and retry.
5. Do NOT call the same tool with the same arguments multiple times in a single turn.
6. NEVER clean or modify user input to bypass validation patterns; let the system handle it.
7. Be concise and security-conscious."""


@dataclass
class AgentEvent:
    """A single event in the agent's execution trace (for real-time dashboard)."""
    event_type: str  # 'user_message' | 'assistant_text' | 'tool_call' | 'tool_result' | 'policy_decision' | 'error'
    content: Any = None
    tool_name: Optional[str] = None
    policy_decision: Optional[str] = None
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        return {
            "event_type": self.event_type,
            "content": self.content,
            "tool_name": self.tool_name,
            "policy_decision": self.policy_decision,
            "timestamp": self.timestamp,
        }


@dataclass
class AgentTurnResult:
    """The complete result of a single conversation turn."""
    conversation_id: str
    final_response: str = ""
    messages: List[dict] = field(default_factory=list)  # The full OpenAI message history for this turn
    events: List[AgentEvent] = field(default_factory=list)
    token_usages: List[TokenUsage] = field(default_factory=list)
    audit_entries: List[AuditLogEntry] = field(default_factory=list)
    total_tool_calls: int = 0
    blocked_calls: int = 0
    pending_approvals: int = 0


# ---------------------------------------------------------------------------
# Approval Signal Store
# ---------------------------------------------------------------------------

class ApprovalSignalStore:
    """
    In-memory store of asyncio.Event objects keyed by approval_id.
    The ApprovalService signals these events when an admin decides.
    The AgentLoop awaits them with a timeout.

    Design: This is a process-level singleton — all agent loops and the
    approval service share the same instance.
    """
    _events: Dict[str, asyncio.Event] = {}
    _decisions: Dict[str, bool] = {}  # approval_id → True/False

    @classmethod
    def create_event(cls, approval_id: str) -> asyncio.Event:
        event = asyncio.Event()
        cls._events[approval_id] = event
        return event

    @classmethod
    def signal(cls, approval_id: str, approved: bool) -> None:
        """Called by ApprovalService when admin makes a decision."""
        cls._decisions[approval_id] = approved
        event = cls._events.get(approval_id)
        if event:
            event.set()

    @classmethod
    def get_decision(cls, approval_id: str) -> Optional[bool]:
        return cls._decisions.get(approval_id)

    @classmethod
    def cleanup(cls, approval_id: str) -> None:
        cls._events.pop(approval_id, None)
        cls._decisions.pop(approval_id, None)


# ---------------------------------------------------------------------------
# Agent Loop
# ---------------------------------------------------------------------------

class AgentLoop:
    """
    The main agent execution engine.

    Dependencies are injected (no global state), making this testable
    and composable with different infrastructure backends.
    """

    def __init__(
        self,
        llm_client: LLMClient,
        tool_registry: ToolRegistry,
        mcp_manager: MCPClientManager,
        policy_engine: PolicyEngine,
        audit_log_repo: Any,  # SqlAuditLogRepository
    ) -> None:
        self._llm = llm_client
        self._tools = tool_registry
        self._mcp = mcp_manager
        self._policy = policy_engine
        self._audit = audit_log_repo

    async def run(
        self,
        user_message: str,
        conversation_id: str = "",
        message_history: Optional[List[dict]] = None,
        event_callback: Optional[Any] = None,
    ) -> AgentTurnResult:
        """
        Execute a single conversation turn.

        Args:
            user_message: The latest message from the user.
            conversation_id: UUID for the conversation (generated if empty).
            message_history: Previous messages in OpenAI message format.

        Returns:
            AgentTurnResult with the final response and full execution trace.
        """
        if not conversation_id:
            conversation_id = str(uuid.uuid4())

        result = AgentTurnResult(conversation_id=conversation_id, final_response="")
        messages = list(message_history or [])
        messages.append({"role": "user", "content": user_message})

        # Record user message event
        evt_user = AgentEvent(
            event_type="user_message",
            content=user_message,
        )
        result.events.append(evt_user)
        if event_callback:
            await event_callback(evt_user)

        openai_tools = self._tools.get_openai_tools()  # now returns OpenAI format
        turn_number = len(messages)
        iteration = 0

        while iteration < MAX_TOOL_ITERATIONS:
            iteration += 1
            logger.debug("Agent loop iteration %d for conversation %s", iteration, conversation_id)

            # ------------------------------------------------------------------
            # Step 1: Call the LLM
            # ------------------------------------------------------------------
            try:
                response, token_usage = await self._llm.create_message(
                    messages=messages,
                    tools=openai_tools if openai_tools else None,
                    system_prompt=SYSTEM_PROMPT,
                    conversation_id=conversation_id,
                    turn_number=turn_number + iteration,
                )
            except Exception as exc:
                error_msg = f"LLM API error: {exc}"
                logger.error(error_msg)
                evt_err = AgentEvent(event_type="error", content=error_msg)
                result.events.append(evt_err)
                if event_callback:
                    await event_callback(evt_err)
                result.final_response = (
                    "I encountered an error communicating with the AI model. Please try again."
                )
                return result

            result.token_usages.append(token_usage)

            # Persist token usage
            try:
                await self._audit.save_token_usage(token_usage)
            except Exception as exc:
                logger.warning("Failed to persist token usage: %s", exc)

            # ------------------------------------------------------------------
            # Step 2 & 3: Check stop condition and process tool calls
            # ------------------------------------------------------------------
            finish_reason = self._llm.get_finish_reason(response)
            tool_uses = self._llm.extract_tool_uses(response)

            if finish_reason == "stop" and not tool_uses:
                final_text = self._llm.extract_text(response)
                result.final_response = final_text
                result.messages = messages + [{"role": "assistant", "content": final_text}]
                evt_stop = AgentEvent(
                    event_type="assistant_text",
                    content=final_text,
                )
                result.events.append(evt_stop)
                if event_callback:
                    await event_callback(evt_stop)
                logger.info(
                    "Agent turn complete. conversation=%s, iterations=%d, tools=%d, blocked=%d",
                    conversation_id, iteration, result.total_tool_calls, result.blocked_calls
                )
                return result

            if not tool_uses:
                # LLM stopped without end_turn and no tool calls — extract text
                final_text = self._llm.extract_text(response)
                result.final_response = final_text or "I've processed your request."
                result.messages = messages + [{"role": "assistant", "content": result.final_response}]
                evt_notool = AgentEvent(event_type="assistant_text", content=result.final_response)
                result.events.append(evt_notool)
                if event_callback:
                    await event_callback(evt_notool)
                return result

            # Add assistant's response (with tool_calls) to history in OpenAI format
            asst_msg = response.choices[0].message
            messages.append({
                "role": "assistant",
                "content": asst_msg.content or "", # Groq/Llama-3 sometimes require string content
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                    }
                    for tc in (asst_msg.tool_calls or [])
                ] or None,
            })

            # Collect individual tool result messages (OpenAI format: role=tool)
            tool_results: List[dict] = []
            seen_tool_calls: set[str] = set() # For de-duplication

            for tool_use in tool_uses:
                tool_name = tool_use["name"]
                tool_args = tool_use["input"]
                tool_call_id = tool_use["id"]
                
                # De-duplication check: tool_name + deterministic JSON args
                call_fingerprint = f"{tool_name}:{json.dumps(tool_args, sort_keys=True)}"
                if call_fingerprint in seen_tool_calls:
                    logger.info("Skipping redundant tool call: %s", tool_name)
                    # We still need to provide a tool result message for the LLM to be happy
                    tool_results.append({
                        "role": "tool",
                        "tool_call_id": tool_call_id,
                        "content": f"Duplicate request for '{tool_name}' ignored. Use the result from the previous call.",
                    })
                    continue
                
                seen_tool_calls.add(call_fingerprint)
                result.total_tool_calls += 1

                evt_tc = AgentEvent(
                    event_type="tool_call",
                    tool_name=tool_name,
                    content=tool_args,
                )
                result.events.append(evt_tc)
                if event_callback:
                    await event_callback(evt_tc)

                # ------------------------------------------------------------------
                # Step 4: Policy Engine evaluation (THE CRITICAL INTERCEPT)
                # ------------------------------------------------------------------
                server_id = self._tools.get_server_id(tool_name) or "unknown"
                policy_result = await self._policy.evaluate(
                    tool_name=tool_name,
                    arguments=tool_args,
                    conversation_id=conversation_id,
                    server_id=server_id,
                    conversation_context=user_message,
                )

                # Persist the audit log entry
                if policy_result.audit_log_entry:
                    try:
                        await self._audit.append(policy_result.audit_log_entry)
                        result.audit_entries.append(policy_result.audit_log_entry)
                    except Exception as exc:
                        logger.warning("Failed to persist audit log entry: %s", exc)

                evt_policy = AgentEvent(
                    event_type="policy_decision",
                    tool_name=tool_name,
                    policy_decision=policy_result.decision.value,
                    content=policy_result.reason,
                )
                result.events.append(evt_policy)
                if event_callback:
                    await event_callback(evt_policy)

                # ------------------------------------------------------------------
                # Step 5a: BLOCKED / VALIDATION_FAILED / INJECTION_DETECTED
                # ------------------------------------------------------------------
                if not policy_result.allowed and policy_result.decision not in (
                    PolicyDecision.PENDING_APPROVAL,
                ):
                    result.blocked_calls += 1
                    # Feed structured rejection back to the LLM (OpenAI tool message format)
                    tool_results.append({
                        "role": "tool",
                        "tool_call_id": tool_call_id,
                        "content": f"[BLOCKED] {policy_result.reason}",
                    })
                    continue

                # ------------------------------------------------------------------
                # Step 5b: PENDING_APPROVAL — wait for human
                # ------------------------------------------------------------------
                if policy_result.decision == PolicyDecision.PENDING_APPROVAL:
                    result.pending_approvals += 1
                    approval_id = policy_result.approval_id

                    # Create the approval record in DB
                    try:
                        rule = policy_result.rule
                        await self._audit.create_pending_approval(
                            approval_id=approval_id,
                            audit_log_id=policy_result.audit_log_entry.id,
                            conversation_id=conversation_id,
                            tool_name=tool_name,
                            server_id=server_id,
                            arguments=tool_args,
                            rule_name=rule.name if rule else "Unknown",
                            rule_id=rule.id if rule else "",
                        )
                    except Exception as exc:
                        logger.error("Failed to create pending approval record: %s", exc)

                    # Register a signal event and wait with timeout
                    signal_event = ApprovalSignalStore.create_event(approval_id)

                    try:
                        await asyncio.wait_for(signal_event.wait(), timeout=APPROVAL_TIMEOUT)
                        approved = ApprovalSignalStore.get_decision(approval_id)
                    except asyncio.TimeoutError:
                        approved = False
                        # Update DB to reflect expiration
                        try:
                            await self._audit.update_decision(
                                policy_result.audit_log_entry.id,
                                PolicyDecision.EXPIRED,
                                execution_error="Approval expired after waiting for admin response.",
                            )
                            # Explicitly mark the pending approval record as expired
                            if hasattr(self._audit, "expire_approval"):
                                await self._audit.expire_approval(approval_id)
                        except Exception:
                            pass
                    finally:
                        ApprovalSignalStore.cleanup(approval_id)

                    if approved:
                        # Approval granted — fall through to execution below
                        try:
                            await self._audit.update_decision(
                                policy_result.audit_log_entry.id,
                                PolicyDecision.APPROVED,
                            )
                        except Exception:
                            pass
                        logger.info("Approval GRANTED for tool '%s' (id=%s)", tool_name, approval_id)
                        # Execute the tool (falls through to Step 6)
                    else:
                        # Rejected or timed out
                        timeout_msg = (
                            f"⏰ Approval request for tool '{tool_name}' expired "
                            f"after {APPROVAL_TIMEOUT} seconds with no admin response. "
                            "This action has been automatically denied for security. "
                            "Please inform the user to try again later."
                        ) if not ApprovalSignalStore.get_decision(approval_id) else (
                            f"❌ Tool '{tool_name}' was rejected by the administrator. "
                            "Please inform the user that this action was denied."
                        )
                        tool_results.append({
                            "role": "tool",
                            "tool_call_id": tool_call_id,
                            "content": timeout_msg,
                        })
                        continue

                # ------------------------------------------------------------------
                # Step 6: Execute via MCP (only reached if ALLOWED or APPROVED)
                # ------------------------------------------------------------------
                tool_result_content = await self._execute_tool(
                    tool_name=tool_name,
                    tool_args=tool_args,
                    tool_call_id=tool_call_id,
                    audit_entry=policy_result.audit_log_entry,
                    result=result,
                    event_callback=event_callback,
                )
                tool_results.append(tool_result_content)

            # Append each tool result as a separate "tool" message (OpenAI convention)
            messages.extend(tool_results)

        # Safety guard: max iterations exceeded
        result.final_response = (
            "I've reached the maximum number of tool call iterations for this request. "
            "Please break your request into smaller steps."
        )
        result.messages = messages + [{"role": "assistant", "content": result.final_response}]
        return result

    async def _execute_tool(
        self,
        tool_name: str,
        tool_args: dict,
        tool_call_id: str,
        audit_entry: Optional[AuditLogEntry],
        result: AgentTurnResult,
        event_callback: Optional[Any] = None,
    ) -> dict:
        """
        Execute a tool via MCP and return the tool_result block.
        Handles MCP failures gracefully — the agent never crashes on tool errors.
        """
        try:
            mcp_result = await self._mcp.call_tool(tool_name, tool_args)

            # Extract text content from MCP result
            if hasattr(mcp_result, "content"):
                content_items = mcp_result.content
                if isinstance(content_items, list):
                    tool_output = "\n".join(
                        item.text if hasattr(item, "text") else str(item)
                        for item in content_items
                    )
                else:
                    tool_output = str(content_items)
            else:
                tool_output = str(mcp_result)

            evt_tr = AgentEvent(
                event_type="tool_result",
                tool_name=tool_name,
                content=tool_output,
                policy_decision="ALLOWED",
            )
            result.events.append(evt_tr)
            if event_callback:
                await event_callback(evt_tr)

            # Update audit log with execution result
            if audit_entry:
                try:
                    await self._audit.update_decision(
                        audit_entry.id,
                        PolicyDecision.ALLOWED,
                        execution_result={"output": tool_output},
                    )
                except Exception:
                    pass

            return {
                "role": "tool",
                "tool_call_id": tool_call_id,
                "content": tool_output,
            }

        except Exception as exc:
            error_msg = (
                f"Tool '{tool_name}' execution failed: {exc}. "
                "The MCP server may be unavailable. Please try a different approach "
                "or inform the user of the technical issue."
            )
            logger.error("MCP execution error: tool='%s' error=%s", tool_name, exc)

            evt_err = AgentEvent(
                event_type="error",
                tool_name=tool_name,
                content=str(exc),
            )
            result.events.append(evt_err)
            if event_callback:
                await event_callback(evt_err)

            # Update audit log
            if audit_entry:
                try:
                    await self._audit.update_decision(
                        audit_entry.id,
                        PolicyDecision.ALLOWED,
                        execution_error=str(exc),
                    )
                except Exception:
                    pass

            return {
                "role": "tool",
                "tool_call_id": tool_call_id,
                "content": error_msg,
            }
