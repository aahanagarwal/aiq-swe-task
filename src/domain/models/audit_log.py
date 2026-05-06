"""
src/domain/models/audit_log.py

Domain Entity: AuditLogEntry
-----------------------------
An immutable record of a single tool-call event as it passed through the
policy engine. This is the source of truth for the admin's audit trail.

Once created, an AuditLogEntry should never be mutated — only appended to.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class PolicyDecision(str, Enum):
    """
    The verdict returned by the Policy Engine for a given tool invocation.
    """
    ALLOWED = "ALLOWED"
    """Tool executed normally — no active blocking rules matched."""

    BLOCKED = "BLOCKED"
    """Tool was denied by an active BLOCK rule."""

    PENDING_APPROVAL = "PENDING_APPROVAL"
    """Tool is paused, awaiting human sign-off (HUMAN_APPROVAL rule)."""

    APPROVED = "APPROVED"
    """Admin approved a previously pending tool call; execution proceeded."""

    REJECTED = "REJECTED"
    """Admin rejected the pending approval; tool was not executed."""

    VALIDATION_FAILED = "VALIDATION_FAILED"
    """An INPUT_VALIDATION rule matched but the arguments failed validation."""

    INJECTION_DETECTED = "INJECTION_DETECTED"
    """The prompt injection detector flagged the tool call as potentially malicious."""

    TIMEOUT = "TIMEOUT"
    """Human approval was not received within the configured timeout window."""

    EXPIRED = "EXPIRED"
    """The approval request has expired and is no longer valid."""


@dataclass
class AuditLogEntry:
    """
    Entity: AuditLogEntry
    ----------------------
    Captures the full context of a single policy evaluation event.

    Design note: arguments and execution_result are stored as dicts (JSON in DB)
    to support arbitrary tool schemas without schema migrations.
    """

    # Identity
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    # Conversation context
    conversation_id: str = ""
    """Links this entry to a user session."""

    # Tool invocation
    tool_name: str = ""
    """Name of the MCP tool the agent attempted to invoke."""

    server_id: str = ""
    """Which MCP server hosts this tool (e.g., 'sqlite', 'cloud_provisioner')."""

    arguments: dict[str, Any] = field(default_factory=dict)
    """Raw arguments the LLM passed to the tool call."""

    # Policy evaluation result
    policy_decision: PolicyDecision = PolicyDecision.ALLOWED
    """The verdict from the Policy Engine."""

    rule_applied: str | None = None
    """Name of the rule that was triggered (for BLOCKED/VALIDATION_FAILED/PENDING)."""

    rule_id: str | None = None
    """ID of the rule that was triggered."""

    rejection_reason: str | None = None
    """Human-readable reason for the rejection / block (echoed back to the LLM)."""

    # Execution outcome (populated post-execution for ALLOWED calls)
    execution_result: dict[str, Any] | None = None
    """The raw result returned by the MCP tool (None if blocked)."""

    execution_error: str | None = None
    """Error message if the MCP call itself failed (network, tool crash, etc.)."""

    duration_ms: int = 0
    """End-to-end time from policy check start to MCP response, in milliseconds."""

    # Timestamps
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def to_dict(self) -> dict[str, Any]:
        """Serialize for API / dashboard consumption."""
        return {
            "id": self.id,
            "conversation_id": self.conversation_id,
            "tool_name": self.tool_name,
            "server_id": self.server_id,
            "arguments": self.arguments,
            "policy_decision": self.policy_decision.value,
            "rule_applied": self.rule_applied,
            "rule_id": self.rule_id,
            "rejection_reason": self.rejection_reason,
            "execution_result": self.execution_result,
            "execution_error": self.execution_error,
            "duration_ms": self.duration_ms,
            "timestamp": self.timestamp.isoformat(),
        }
