"""
src/application/policy_engine/engine.py

THE POLICY ENGINE — Core Middleware
=====================================
This module is the most critical component of the Guarded AI Agent.
It sits PRECISELY between the Agent's decision to call a tool and the
actual MCP transport execution.

Flow:
  AgentLoop.run() → [LLM decides to call tool] → PolicyEngine.evaluate()
    → Decision: ALLOW | BLOCK | PENDING | VALIDATION_FAILED | INJECTION_DETECTED
  → If ALLOW: MCPClientManager.call_tool()
  → If BLOCK/VALIDATION_FAILED: return structured rejection to LLM
  → If PENDING: pause, wait for human approval

Key Design Properties:
  1. INSTANT PROPAGATION: Rule changes applied via the dashboard are visible
     to the NEXT tool call without any agent restart. Achieved via a short-TTL
     cache (default 1 second). The engine re-reads rules from DB on every cache
     miss.

  2. PRIORITY ORDER: Rules are evaluated in strict priority order:
     BLOCK (1) → INPUT_VALIDATION (2) → HUMAN_APPROVAL (3)
     This ensures the most restrictive rules always take precedence.

  3. CONFLICT RESOLUTION: When multiple rules of the same type match a tool,
     the first matching rule (by priority, then creation order) wins.
     See QNA.md for the full conflict resolution policy.

  4. INJECTION DETECTION runs as a pre-check before any rule evaluation.
     Injections are blocked regardless of what policy rules say.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Optional

from cachetools import TTLCache

from src.application.policy_engine.injection_detector import (
    InjectionCheckResult,
    check_for_injection,
)
from src.application.policy_engine.validators import validate_input
from src.domain.models.audit_log import AuditLogEntry, PolicyDecision
from src.domain.models.policy import PolicyRule, RuleType

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Policy Decision DTO
# ---------------------------------------------------------------------------

@dataclass
class PolicyDecisionResult:
    """
    The structured verdict returned by PolicyEngine.evaluate().
    The AgentLoop reads this to decide what to do next.
    """
    decision: PolicyDecision
    """The overall verdict."""

    allowed: bool = False
    """Shortcut: True only when decision == ALLOWED."""

    rule: Optional[PolicyRule] = None
    """The rule that triggered this decision (None if ALLOWED with no rules)."""

    reason: str = ""
    """Human-readable explanation, echoed back to the LLM as tool error content."""

    approval_id: Optional[str] = None
    """Set when decision == PENDING_APPROVAL; the AgentLoop waits on this ID."""

    audit_log_entry: Optional[AuditLogEntry] = None
    """The audit log entry created for this evaluation (pre-persisted by caller)."""

    injection_result: Optional[InjectionCheckResult] = None
    """Set when an injection was detected."""


# ---------------------------------------------------------------------------
# Policy Engine
# ---------------------------------------------------------------------------

class PolicyEngine:
    """
    Stateless middleware that evaluates tool calls against active policy rules.

    The engine itself holds no mutable state beyond the rule cache. It depends
    on the policy repository (injected via the session factory) for rule data,
    and on the audit log repository for persisting decisions.

    Cache Strategy:
      - Rules are cached in a TTLCache with a configurable TTL (default: 1s).
      - Any rule change (create/update/delete/toggle) must call invalidate_cache()
        to ensure the next evaluation fetches fresh data.
      - The 1-second TTL acts as a safety net even if invalidation is missed.
    """

    # Shared cache across all engine instances (singleton pattern for rules)
    _rules_cache: TTLCache = TTLCache(
        maxsize=1,
        ttl=float(os.getenv("POLICY_CACHE_TTL", "1")),
    )

    def __init__(
        self,
        session_factory: Any,  # Callable[[], AsyncContextManager[AsyncSession]]
        approval_repo: Optional[Any] = None,
    ) -> None:
        """
        Args:
            session_factory: Async session factory (AsyncSessionLocal from engine.py).
            approval_repo: Optional reference to the audit log repo for creating
                           pending approval records.
        """
        self._session_factory = session_factory
        self._approval_repo = approval_repo

    # ------------------------------------------------------------------
    # Cache Management
    # ------------------------------------------------------------------

    @classmethod
    def invalidate_cache(cls) -> None:
        """
        Force-expire the rules cache.
        Called by the API router after any rule is created/updated/deleted.
        Ensures the very next evaluate() call fetches fresh rules from DB.
        """
        cls._rules_cache.clear()
        logger.debug("Policy Engine: rules cache invalidated.")

    async def _get_active_rules(self) -> list[PolicyRule]:
        """
        Return active rules from cache or DB.
        TTL ensures automatic refresh even without explicit invalidation.
        """
        cache_key = "active_rules"
        if cache_key in self._rules_cache:
            return self._rules_cache[cache_key]

        # Cache miss — fetch from DB
        from src.infrastructure.database.engine import AsyncSessionLocal
        from src.infrastructure.repositories.sql_policy_repository import SqlPolicyRepository

        async with AsyncSessionLocal() as session:
            repo = SqlPolicyRepository(session)
            rules = await repo.get_active()

        self._rules_cache[cache_key] = rules
        logger.debug("Policy Engine: loaded %d active rules from DB.", len(rules))
        return rules

    # ------------------------------------------------------------------
    # Main Evaluation Entry Point
    # ------------------------------------------------------------------

    async def evaluate(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        conversation_id: str = "",
        server_id: str = "",
        conversation_context: Optional[str] = None,
    ) -> PolicyDecisionResult:
        """
        Evaluate a proposed tool call against all active policy rules.

        This method is the SOLE gateway between the AgentLoop and MCP execution.
        Every tool call MUST pass through here.

        Evaluation order (strict):
          0. Injection detection (pre-check, always runs)
          1. BLOCK rules (priority 1)
          2. INPUT_VALIDATION rules (priority 2)
          3. HUMAN_APPROVAL rules (priority 3)
          4. Default: ALLOW

        Args:
            tool_name: The MCP tool name the agent wants to call.
            arguments: The arguments dict from the LLM's tool_use block.
            conversation_id: Current conversation UUID (for audit log).
            server_id: Which MCP server hosts this tool (for audit log).
            conversation_context: Latest user message text (for injection check).

        Returns:
            PolicyDecisionResult with the verdict and supporting data.
        """
        start_time = time.monotonic()
        logger.info(
            "PolicyEngine.evaluate: tool='%s' conversation='%s'",
            tool_name, conversation_id
        )

        # ------------------------------------------------------------------
        # STEP 0: Prompt Injection Detection
        # ------------------------------------------------------------------
        injection_result = check_for_injection(
            tool_name=tool_name,
            arguments=arguments,
            conversation_context=conversation_context,
        )

        if injection_result.is_injection:
            duration_ms = int((time.monotonic() - start_time) * 1000)
            reason = (
                f"⚠️ SECURITY ALERT: Prompt injection attempt detected. "
                f"Reason: {injection_result.reason}. "
                f"Confidence: {injection_result.confidence:.0%}. "
                "This tool call has been blocked by the security system."
            )
            logger.warning(
                "INJECTION DETECTED: tool='%s' reason='%s' confidence=%.2f",
                tool_name, injection_result.reason, injection_result.confidence
            )
            entry = AuditLogEntry(
                conversation_id=conversation_id,
                tool_name=tool_name,
                server_id=server_id,
                arguments=arguments,
                policy_decision=PolicyDecision.INJECTION_DETECTED,
                rejection_reason=reason,
                duration_ms=duration_ms,
            )
            return PolicyDecisionResult(
                decision=PolicyDecision.INJECTION_DETECTED,
                allowed=False,
                reason=reason,
                audit_log_entry=entry,
                injection_result=injection_result,
            )

        # ------------------------------------------------------------------
        # STEP 1-3: Rule Evaluation
        # ------------------------------------------------------------------
        rules = await self._get_active_rules()

        # Filter to rules that match this tool (supports '*' wildcard)
        applicable_rules = [r for r in rules if r.matches_tool(tool_name)]

        if not applicable_rules:
            # No applicable rules → default ALLOW
            duration_ms = int((time.monotonic() - start_time) * 1000)
            entry = AuditLogEntry(
                conversation_id=conversation_id,
                tool_name=tool_name,
                server_id=server_id,
                arguments=arguments,
                policy_decision=PolicyDecision.ALLOWED,
                duration_ms=duration_ms,
            )
            return PolicyDecisionResult(
                decision=PolicyDecision.ALLOWED,
                allowed=True,
                audit_log_entry=entry,
            )

        # Evaluate in priority order
        for rule in sorted(applicable_rules, key=lambda r: r.priority):
            result = await self._evaluate_single_rule(
                rule=rule,
                tool_name=tool_name,
                arguments=arguments,
                conversation_id=conversation_id,
                server_id=server_id,
                start_time=start_time,
            )
            if result is not None:
                return result

        # All rules evaluated without blocking → ALLOW
        duration_ms = int((time.monotonic() - start_time) * 1000)
        entry = AuditLogEntry(
            conversation_id=conversation_id,
            tool_name=tool_name,
            server_id=server_id,
            arguments=arguments,
            policy_decision=PolicyDecision.ALLOWED,
            duration_ms=duration_ms,
        )
        return PolicyDecisionResult(
            decision=PolicyDecision.ALLOWED,
            allowed=True,
            audit_log_entry=entry,
        )

    async def _evaluate_single_rule(
        self,
        rule: PolicyRule,
        tool_name: str,
        arguments: dict[str, Any],
        conversation_id: str,
        server_id: str,
        start_time: float,
    ) -> Optional[PolicyDecisionResult]:
        """
        Evaluate a single rule. Returns a PolicyDecisionResult if the rule
        fires (blocking the call), or None if the rule passes (continue checking).
        """
        duration_ms = int((time.monotonic() - start_time) * 1000)

        # --- BLOCK rule ---
        if rule.rule_type == RuleType.BLOCK:
            reason = (
                f"🚫 Tool '{tool_name}' is blocked by policy rule '{rule.name}'. "
                f"{rule.description or 'This action is not permitted.'}"
            )
            logger.info("BLOCK rule '%s' triggered for tool '%s'.", rule.name, tool_name)
            entry = AuditLogEntry(
                conversation_id=conversation_id,
                tool_name=tool_name,
                server_id=server_id,
                arguments=arguments,
                policy_decision=PolicyDecision.BLOCKED,
                rule_applied=rule.name,
                rule_id=rule.id,
                rejection_reason=reason,
                duration_ms=duration_ms,
            )
            return PolicyDecisionResult(
                decision=PolicyDecision.BLOCKED,
                allowed=False,
                rule=rule,
                reason=reason,
                audit_log_entry=entry,
            )

        # --- INPUT_VALIDATION rule ---
        if rule.rule_type == RuleType.INPUT_VALIDATION and rule.validation_config:
            passed, validation_reason = validate_input(arguments, rule.validation_config)
            if not passed:
                reason = (
                    f"❌ Input validation failed for tool '{tool_name}' "
                    f"(rule: '{rule.name}'): {validation_reason}"
                )
                logger.info(
                    "INPUT_VALIDATION rule '%s' failed for tool '%s': %s",
                    rule.name, tool_name, validation_reason
                )
                entry = AuditLogEntry(
                    conversation_id=conversation_id,
                    tool_name=tool_name,
                    server_id=server_id,
                    arguments=arguments,
                    policy_decision=PolicyDecision.VALIDATION_FAILED,
                    rule_applied=rule.name,
                    rule_id=rule.id,
                    rejection_reason=reason,
                    duration_ms=duration_ms,
                )
                return PolicyDecisionResult(
                    decision=PolicyDecision.VALIDATION_FAILED,
                    allowed=False,
                    rule=rule,
                    reason=reason,
                    audit_log_entry=entry,
                )
            # Validation passed — continue checking other rules
            return None

        # --- HUMAN_APPROVAL rule ---
        if rule.rule_type == RuleType.HUMAN_APPROVAL:
            approval_id = str(uuid.uuid4())
            reason = (
                f"⏳ Tool '{tool_name}' requires human approval "
                f"(rule: '{rule.name}'). "
                "Please wait while an administrator reviews this request."
            )
            logger.info(
                "HUMAN_APPROVAL rule '%s' triggered for tool '%s'. approval_id=%s",
                rule.name, tool_name, approval_id
            )
            entry = AuditLogEntry(
                id=approval_id,  # Use approval_id as entry ID for easy lookup
                conversation_id=conversation_id,
                tool_name=tool_name,
                server_id=server_id,
                arguments=arguments,
                policy_decision=PolicyDecision.PENDING_APPROVAL,
                rule_applied=rule.name,
                rule_id=rule.id,
                rejection_reason=reason,
                duration_ms=duration_ms,
            )
            return PolicyDecisionResult(
                decision=PolicyDecision.PENDING_APPROVAL,
                allowed=False,
                rule=rule,
                reason=reason,
                approval_id=approval_id,
                audit_log_entry=entry,
            )

        # Rule type not handled → pass through (shouldn't happen)
        return None
