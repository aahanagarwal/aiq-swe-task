"""
src/domain/events/domain_events.py

Domain Events
-------------
Lightweight event objects used to signal cross-aggregate state changes.
These events decouple producers (e.g., Policy Engine) from consumers
(e.g., Audit Logger, WebSocket broadcaster).

Pattern: publish via an in-process event bus (asyncio.Queue or similar)
so components remain loosely coupled without a full message broker.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass(frozen=True)
class DomainEvent:
    """Base class for all domain events."""
    event_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    occurred_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass(frozen=True)
class ToolCallIntercepted(DomainEvent):
    """
    Fired when the Policy Engine intercepts a tool call (before execution).
    Consumers: Audit Logger.
    """
    conversation_id: str = ""
    tool_name: str = ""
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ToolCallBlocked(DomainEvent):
    """
    Fired when the Policy Engine blocks a tool call.
    Consumers: Audit Logger, WebSocket broadcaster (live dashboard feed).
    """
    conversation_id: str = ""
    tool_name: str = ""
    rule_name: str = ""
    reason: str = ""


@dataclass(frozen=True)
class ToolCallApprovalRequested(DomainEvent):
    """
    Fired when a HUMAN_APPROVAL rule triggers a pending review.
    Consumers: Audit Logger, Approval queue notifier.
    """
    approval_id: str = ""
    conversation_id: str = ""
    tool_name: str = ""
    arguments: dict[str, Any] = field(default_factory=dict)
    rule_name: str = ""


@dataclass(frozen=True)
class ApprovalDecisionMade(DomainEvent):
    """
    Fired when an admin approves or rejects a pending approval.
    Consumers: AgentLoop (to resume or cancel the paused call).
    """
    approval_id: str = ""
    approved: bool = False
    admin_comment: str = ""


@dataclass(frozen=True)
class PolicyRuleChanged(DomainEvent):
    """
    Fired when a rule is created, updated, toggled, or deleted.
    Consumers: PolicyEngine cache invalidator.
    """
    rule_id: str = ""
    action: str = ""  # 'created' | 'updated' | 'deleted' | 'toggled'


@dataclass(frozen=True)
class InjectionAttemptDetected(DomainEvent):
    """
    Fired when the injection detector flags a suspicious tool call.
    Consumers: Audit Logger, Security alerting (if configured).
    """
    conversation_id: str = ""
    tool_name: str = ""
    detection_reason: str = ""
    confidence: float = 0.0
