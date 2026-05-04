"""
src/application/services/approval_service.py

ApprovalService — Human-in-the-Loop Orchestration
---------------------------------------------------
Manages the lifecycle of pending approval requests:
  1. Admin lists pending approvals via the dashboard.
  2. Admin clicks Approve or Reject.
  3. ApprovalService updates the DB record and signals the waiting AgentLoop.
  4. The AgentLoop resumes execution (or returns rejection to LLM).

The signal mechanism uses ApprovalSignalStore (in-process asyncio.Event objects),
which means approvals are processed in real-time without polling.
"""
from __future__ import annotations

import logging
from typing import Any, List, Optional

from src.application.agent.agent_loop import ApprovalSignalStore
from src.application.policy_engine.engine import PolicyEngine
from src.domain.models.audit_log import PolicyDecision
from src.infrastructure.database.engine import AsyncSessionLocal
from src.infrastructure.repositories.sql_audit_log_repository import SqlAuditLogRepository

logger = logging.getLogger(__name__)


class ApprovalService:
    """Application service for the human approval workflow."""

    async def list_pending(self) -> List[dict]:
        """Return all approvals currently awaiting admin action."""
        async with AsyncSessionLocal() as session:
            repo = SqlAuditLogRepository(session)
            return await repo.get_pending_approvals_list()

    async def approve(
        self, approval_id: str, admin_comment: str = ""
    ) -> Optional[dict]:
        """
        Approve a pending tool call.
        Updates the DB and signals the waiting AgentLoop to continue.
        """
        async with AsyncSessionLocal() as session:
            repo = SqlAuditLogRepository(session)
            result = await repo.decide_approval(
                approval_id=approval_id,
                approved=True,
                admin_comment=admin_comment,
            )
            if result is None:
                return None
            await session.commit()

        # Signal the waiting AgentLoop
        ApprovalSignalStore.signal(approval_id, approved=True)
        logger.info("Approval GRANTED: %s", approval_id)
        return result

    async def reject(
        self, approval_id: str, admin_comment: str = ""
    ) -> Optional[dict]:
        """
        Reject a pending tool call.
        Updates the DB and signals the waiting AgentLoop to cancel.
        """
        async with AsyncSessionLocal() as session:
            repo = SqlAuditLogRepository(session)
            result = await repo.decide_approval(
                approval_id=approval_id,
                approved=False,
                admin_comment=admin_comment,
            )
            if result is None:
                return None
            # Also update the audit log entry decision
            await repo.update_decision(
                approval_id,  # audit_log entry id == approval_id
                PolicyDecision.REJECTED,
            )
            await session.commit()

        # Signal the waiting AgentLoop
        ApprovalSignalStore.signal(approval_id, approved=False)
        logger.info("Approval REJECTED: %s", approval_id)
        return result
