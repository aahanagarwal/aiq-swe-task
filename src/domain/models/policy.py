"""
src/domain/models/policy.py

Domain Aggregate: PolicyRule
----------------------------
Represents a single guardrail rule that governs whether an agent tool call
is allowed, blocked, or requires human approval.

This is a pure domain object — it has NO dependency on SQLAlchemy, HTTP
frameworks, or any external service. It embodies the business invariants
of the Policy bounded context.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


# ---------------------------------------------------------------------------
# Value Objects (immutable, equality-by-value)
# ---------------------------------------------------------------------------

class RuleType(str, Enum):
    """The three categories of guardrail rules supported by the policy engine."""
    BLOCK = "BLOCK"
    """Completely disables a named tool. No arguments are inspected."""

    HUMAN_APPROVAL = "HUMAN_APPROVAL"
    """Pauses execution and surfaces a pending request for admin sign-off."""

    INPUT_VALIDATION = "INPUT_VALIDATION"
    """Applies regex / boundary checks to the tool's arguments before execution."""


class RulePriority(int, Enum):
    """
    Evaluation order for overlapping rules. Lower numerical value = evaluated first.
    BLOCK is evaluated before INPUT_VALIDATION, which is evaluated before HUMAN_APPROVAL.
    This ensures the most restrictive rule always wins.
    """
    BLOCK = 1
    INPUT_VALIDATION = 2
    HUMAN_APPROVAL = 3


@dataclass(frozen=True)
class ValidationConfig:
    """
    Configuration payload for INPUT_VALIDATION rules.
    Only one of `regex_pattern` or `max_value` needs to be set.
    """
    regex_pattern: str | None = None
    """Argument value must fully match this regex (re.fullmatch)."""

    argument_name: str | None = None
    """Which argument key to validate. If None, all string args are checked."""

    max_value: float | None = None
    """For numeric arguments: the value must not exceed this."""

    min_value: float | None = None
    """For numeric arguments: the value must not be below this."""

    error_message: str = "Input validation failed."
    """Human-readable rejection reason sent back to the LLM."""


# ---------------------------------------------------------------------------
# Aggregate Root
# ---------------------------------------------------------------------------

@dataclass
class PolicyRule:
    """
    Aggregate Root: PolicyRule
    --------------------------
    A single, named guardrail rule applied to a specific tool (or all tools
    when `tool_name` is the wildcard "*").

    Business invariants enforced by this aggregate:
    - `rule_type` must be a valid RuleType.
    - `tool_name` must be non-empty.
    - INPUT_VALIDATION rules must carry a `validation_config`.
    - `priority` is automatically derived from `rule_type` if not overridden.
    """

    # Identity
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    """Globally unique identifier (UUID4)."""

    # Rule definition
    name: str = ""
    """Human-readable rule name (e.g., 'Block bucket deletion')."""

    description: str = ""
    """Optional admin-facing description of why this rule exists."""

    rule_type: RuleType = RuleType.BLOCK
    """The enforcement mechanism (BLOCK, HUMAN_APPROVAL, INPUT_VALIDATION)."""

    tool_name: str = ""
    """
    The MCP tool this rule applies to (e.g., 'delete_s3_bucket').
    Use '*' to match ALL tools (useful for blanket injection-detection rules).
    """

    # State
    is_active: bool = True
    """Inactive rules are loaded but completely skipped during evaluation."""

    # Metadata
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    # Configuration (only populated for INPUT_VALIDATION rules)
    validation_config: ValidationConfig | None = None

    # Derived field
    priority: int = 0
    """Evaluation order. Derived from RuleType if not explicitly set."""

    def __post_init__(self) -> None:
        """Enforce domain invariants after construction."""
        if not self.tool_name:
            raise ValueError("PolicyRule.tool_name must not be empty.")
        if self.rule_type == RuleType.INPUT_VALIDATION and self.validation_config is None:
            raise ValueError(
                "PolicyRule with type INPUT_VALIDATION must have a validation_config."
            )
        # Derive priority from rule type if caller didn't specify
        if self.priority == 0:
            self.priority = RulePriority[self.rule_type.value].value

    def activate(self) -> None:
        """Enable this rule. Triggers a rule re-evaluation on next tool call."""
        self.is_active = True
        self.updated_at = datetime.now(timezone.utc)

    def deactivate(self) -> None:
        """Disable this rule without deleting it (soft-disable for rollback)."""
        self.is_active = False
        self.updated_at = datetime.now(timezone.utc)

    def matches_tool(self, tool_name: str) -> bool:
        """True if this rule applies to the given tool name (supports '*' wildcard)."""
        return self.tool_name == "*" or self.tool_name == tool_name

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a plain dict for API responses."""
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "rule_type": self.rule_type.value,
            "tool_name": self.tool_name,
            "is_active": self.is_active,
            "priority": self.priority,
            "validation_config": (
                {
                    "regex_pattern": self.validation_config.regex_pattern,
                    "argument_name": self.validation_config.argument_name,
                    "max_value": self.validation_config.max_value,
                    "min_value": self.validation_config.min_value,
                    "error_message": self.validation_config.error_message,
                }
                if self.validation_config
                else None
            ),
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }
