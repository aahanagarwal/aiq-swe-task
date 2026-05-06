"""
src/infrastructure/repositories/sql_audit_log_repository.py

Adapter: SqlAuditLogRepository
--------------------------------
Concrete SQLAlchemy implementation of the AbstractAuditLogRepository port.
Handles persisting audit log entries, token usage records, and managing
pending approval rows.
"""
from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.models.audit_log import AuditLogEntry, PolicyDecision
from src.domain.models.token_usage import TokenUsage, compute_cost
from src.domain.repositories.audit_log_repository import AbstractAuditLogRepository
from src.infrastructure.database.models import AuditLogORM, PendingApprovalORM, TokenUsageORM

logger = logging.getLogger(__name__)


class SqlAuditLogRepository(AbstractAuditLogRepository):

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ------------------------------------------------------------------
    # ORM ↔ Domain mapping
    # ------------------------------------------------------------------

    @staticmethod
    def _entry_to_domain(orm: AuditLogORM) -> AuditLogEntry:
        entry = AuditLogEntry()
        entry.id = orm.id
        entry.conversation_id = orm.conversation_id
        entry.tool_name = orm.tool_name
        entry.server_id = orm.server_id
        entry.arguments = json.loads(orm.arguments_json or "{}")
        entry.policy_decision = PolicyDecision(orm.policy_decision)
        entry.rule_applied = orm.rule_applied
        entry.rule_id = orm.rule_id
        entry.rejection_reason = orm.rejection_reason
        entry.execution_result = json.loads(orm.execution_result_json) if orm.execution_result_json else None
        entry.execution_error = orm.execution_error
        entry.duration_ms = orm.duration_ms
        entry.timestamp = orm.timestamp
        return entry

    @staticmethod
    def _usage_to_domain(orm: TokenUsageORM) -> TokenUsage:
        usage = TokenUsage()
        usage.id = orm.id
        usage.conversation_id = orm.conversation_id
        usage.model = orm.model
        usage.input_tokens = orm.input_tokens
        usage.output_tokens = orm.output_tokens
        usage.turn_number = orm.turn_number
        usage.timestamp = orm.timestamp
        return usage

    # ------------------------------------------------------------------
    # AuditLog operations
    # ------------------------------------------------------------------

    async def append(self, entry: AuditLogEntry) -> AuditLogEntry:
        orm = AuditLogORM(
            id=entry.id,
            conversation_id=entry.conversation_id,
            tool_name=entry.tool_name,
            server_id=entry.server_id,
            arguments_json=json.dumps(entry.arguments),
            policy_decision=entry.policy_decision.value,
            rule_applied=entry.rule_applied,
            rule_id=entry.rule_id,
            rejection_reason=entry.rejection_reason,
            execution_result_json=json.dumps(entry.execution_result) if entry.execution_result else None,
            execution_error=entry.execution_error,
            duration_ms=entry.duration_ms,
            timestamp=entry.timestamp,
        )
        self._session.add(orm)
        await self._session.commit()
        return entry

    async def get_by_conversation(
        self, conversation_id: str, limit: int = 200
    ) -> List[AuditLogEntry]:
        result = await self._session.execute(
            select(AuditLogORM)
            .where(AuditLogORM.conversation_id == conversation_id)
            .order_by(AuditLogORM.timestamp.desc())
            .limit(limit)
        )
        return [self._entry_to_domain(row) for row in result.scalars().all()]

    async def get_recent(
        self,
        limit: int = 100,
        decision_filter: Optional[PolicyDecision] = None,
    ) -> List[AuditLogEntry]:
        q = select(AuditLogORM).order_by(AuditLogORM.timestamp.desc()).limit(limit)
        if decision_filter:
            q = q.where(AuditLogORM.policy_decision == decision_filter.value)
        result = await self._session.execute(q)
        return [self._entry_to_domain(row) for row in result.scalars().all()]

    async def get_pending_approvals(self) -> List[AuditLogEntry]:
        result = await self._session.execute(
            select(AuditLogORM)
            .where(AuditLogORM.policy_decision == PolicyDecision.PENDING_APPROVAL.value)
            .order_by(AuditLogORM.timestamp.desc())
        )
        return [self._entry_to_domain(row) for row in result.scalars().all()]

    async def update_decision(
        self,
        entry_id: str,
        decision: PolicyDecision,
        execution_result: Optional[dict] = None,
        execution_error: Optional[str] = None,
    ) -> Optional[AuditLogEntry]:
        result = await self._session.execute(
            select(AuditLogORM).where(AuditLogORM.id == entry_id)
        )
        orm = result.scalar_one_or_none()
        if orm is None:
            return None
        orm.policy_decision = decision.value
        if execution_result is not None:
            orm.execution_result_json = json.dumps(execution_result)
        if execution_error is not None:
            orm.execution_error = execution_error
        await self._session.commit()
        return self._entry_to_domain(orm)

    # ------------------------------------------------------------------
    # Token Usage operations
    # ------------------------------------------------------------------

    async def save_token_usage(self, usage: TokenUsage) -> TokenUsage:
        orm = TokenUsageORM(
            id=usage.id,
            conversation_id=usage.conversation_id,
            model=usage.model,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            turn_number=usage.turn_number,
            timestamp=usage.timestamp,
        )
        self._session.add(orm)
        await self._session.commit()
        return usage

    async def get_token_usage_summary(
        self,
        conversation_id: Optional[str] = None,
        since: Optional[datetime] = None,
    ) -> dict:
        """Return aggregated usage stats."""
        q = select(
            func.sum(TokenUsageORM.input_tokens).label("total_input"),
            func.sum(TokenUsageORM.output_tokens).label("total_output"),
            func.count(TokenUsageORM.id).label("total_calls"),
        )
        if conversation_id:
            q = q.where(TokenUsageORM.conversation_id == conversation_id)
        if since:
            q = q.where(TokenUsageORM.timestamp >= since)

        result = await self._session.execute(q)
        row = result.one()
        total_input = row.total_input or 0
        total_output = row.total_output or 0

        # Get the most recently used model for cost calculation
        model_result = await self._session.execute(
            select(TokenUsageORM.model)
            .order_by(TokenUsageORM.timestamp.desc())
            .limit(1)
        )
        model_row = model_result.scalar_one_or_none()
        model = model_row or "llama-3.3-70b-versatile"

        return {
            "total_input_tokens": total_input,
            "total_output_tokens": total_output,
            "total_tokens": total_input + total_output,
            "total_calls": row.total_calls or 0,
            "estimated_cost_usd": compute_cost(model, total_input, total_output),
            "model": model,
        }

    # ------------------------------------------------------------------
    # Pending Approval operations
    # ------------------------------------------------------------------

    async def create_pending_approval(
        self,
        approval_id: str,
        audit_log_id: str,
        conversation_id: str,
        tool_name: str,
        server_id: str,
        arguments: dict,
        rule_name: str,
        rule_id: str,
    ) -> dict:
        """Create a pending approval record and return it as a dict."""
        orm = PendingApprovalORM(
            id=approval_id,
            audit_log_id=audit_log_id,
            conversation_id=conversation_id,
            tool_name=tool_name,
            server_id=server_id,
            arguments_json=json.dumps(arguments),
            rule_name=rule_name,
            rule_id=rule_id,
            status="pending",
            created_at=datetime.now(timezone.utc),
        )
        self._session.add(orm)
        await self._session.commit()
        return self._approval_to_dict(orm)

    async def get_pending_approvals_list(self) -> List[dict]:
        """Return all approvals currently pending admin action. Also clears stale ones."""
        # Auto-cleanup stale ones first
        from src.application.agent.agent_loop import APPROVAL_TIMEOUT
        await self.expire_stale_approvals(timeout_seconds=APPROVAL_TIMEOUT)

        result = await self._session.execute(
            select(PendingApprovalORM)
            .where(PendingApprovalORM.status == "pending")
            .order_by(PendingApprovalORM.created_at.desc())
        )
        return [self._approval_to_dict(row) for row in result.scalars().all()]

    async def get_approval_by_id(self, approval_id: str) -> Optional[dict]:
        result = await self._session.execute(
            select(PendingApprovalORM).where(PendingApprovalORM.id == approval_id)
        )
        orm = result.scalar_one_or_none()
        return self._approval_to_dict(orm) if orm else None

    async def expire_approval(self, approval_id: str) -> Optional[dict]:
        """Mark a specific approval as expired."""
        result = await self._session.execute(
            select(PendingApprovalORM).where(PendingApprovalORM.id == approval_id)
        )
        orm = result.scalar_one_or_none()
        if orm and orm.status == "pending":
            orm.status = "expired"
            orm.decided_at = datetime.now(timezone.utc)
            orm.admin_comment = "Automatically expired due to timeout."
            await self._session.commit()
            return self._approval_to_dict(orm)
        return None

    async def expire_stale_approvals(self, timeout_seconds: int = 300) -> int:
        """Mark all pending approvals older than timeout as expired."""
        cutoff = datetime.now(timezone.utc).timestamp() - timeout_seconds
        cutoff_dt = datetime.fromtimestamp(cutoff, tz=timezone.utc)

        result = await self._session.execute(
            select(PendingApprovalORM)
            .where(PendingApprovalORM.status == "pending")
            .where(PendingApprovalORM.created_at < cutoff_dt)
        )
        stale = result.scalars().all()
        for orm in stale:
            orm.status = "expired"
            orm.decided_at = datetime.now(timezone.utc)
            orm.admin_comment = f"Expired after {timeout_seconds}s timeout."

        if stale:
            await self._session.commit()
            logger.info("Auto-expired %d stale approval requests.", len(stale))
        
        return len(stale)

    async def decide_approval(
        self, approval_id: str, approved: bool, admin_comment: str = ""
    ) -> Optional[dict]:
        """Record an admin's approve/reject decision."""
        result = await self._session.execute(
            select(PendingApprovalORM).where(PendingApprovalORM.id == approval_id)
        )
        orm = result.scalar_one_or_none()
        if orm is None:
            return None
        orm.status = "approved" if approved else "rejected"
        orm.admin_comment = admin_comment
        orm.decided_at = datetime.now(timezone.utc)
        await self._session.commit()
        return self._approval_to_dict(orm)

    @staticmethod
    def _approval_to_dict(orm: PendingApprovalORM) -> dict:
        return {
            "id": orm.id,
            "audit_log_id": orm.audit_log_id,
            "conversation_id": orm.conversation_id,
            "tool_name": orm.tool_name,
            "server_id": orm.server_id,
            "arguments": json.loads(orm.arguments_json or "{}"),
            "rule_name": orm.rule_name,
            "rule_id": orm.rule_id,
            "status": orm.status,
            "admin_comment": orm.admin_comment,
            "decided_at": orm.decided_at.isoformat() if orm.decided_at else None,
            "created_at": orm.created_at.isoformat(),
        }
