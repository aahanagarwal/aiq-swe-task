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
