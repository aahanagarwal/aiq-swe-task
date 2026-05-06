"""
src/domain/repositories/audit_log_repository.py

Abstract Repository: AuditLogRepository
-----------------------------------------
Port for persisting and querying AuditLogEntry entities and TokenUsage records.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import List, Optional

from src.domain.models.audit_log import AuditLogEntry, PolicyDecision
from src.domain.models.token_usage import TokenUsage


class AbstractAuditLogRepository(ABC):

    @abstractmethod
    async def append(self, entry: AuditLogEntry) -> AuditLogEntry:
        """Persist a new audit log entry."""
        ...

    @abstractmethod
    async def get_by_conversation(
        self, conversation_id: str, limit: int = 200
    ) -> List[AuditLogEntry]:
        """Retrieve all log entries for a conversation, newest first."""
        ...

    @abstractmethod
    async def get_recent(
        self,
        limit: int = 100,
        decision_filter: Optional[PolicyDecision] = None,
    ) -> List[AuditLogEntry]:
        """Retrieve recent entries, optionally filtered by decision type."""
        ...

    @abstractmethod
    async def get_pending_approvals(self) -> List[AuditLogEntry]:
        """Return all entries currently in PENDING_APPROVAL state."""
        ...

    @abstractmethod
    async def update_decision(
        self,
        entry_id: str,
        decision: PolicyDecision,
        execution_result: Optional[dict] = None,
        execution_error: Optional[str] = None,
    ) -> Optional[AuditLogEntry]:
        """Update the policy decision on an existing entry (used for approval flows)."""
        ...

    @abstractmethod
    async def save_token_usage(self, usage: TokenUsage) -> TokenUsage:
        """Persist a token usage record."""
        ...

    @abstractmethod
    async def get_token_usage_summary(
        self,
        conversation_id: Optional[str] = None,
        since: Optional[datetime] = None,
    ) -> dict:
        """Return aggregated token usage stats, optionally scoped to a conversation."""
        ...

    @abstractmethod
    async def create_pending_approval(
        self,
        audit_log_id: str,
        conversation_id: str,
        tool_name: str,
        tool_args: dict,
    ) -> str:
        """Create a new pending approval record and return its ID."""
        ...

    @abstractmethod
    async def get_pending_approvals_list(self) -> List[dict]:
        """Return all approvals currently pending admin action."""
        ...

    @abstractmethod
    async def decide_approval(
        self, approval_id: str, approved: bool, admin_comment: str = ""
    ) -> Optional[dict]:
        """Record an admin decision on a pending approval."""
        ...

    @abstractmethod
    async def expire_approval(self, approval_id: str) -> Optional[dict]:
        """Mark a specific approval as expired."""
        ...

    @abstractmethod
    async def expire_stale_approvals(self, timeout_seconds: int = 300) -> int:
        """Mark all stale pending approvals as expired."""
        ...
