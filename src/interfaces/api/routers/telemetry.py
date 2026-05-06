"""
src/interfaces/api/routers/telemetry.py

Telemetry Router
-----------------
Provides audit log access and cost/token analytics.

GET /api/audit-log            — Paginated audit log
GET /api/cost-summary         — Aggregated token usage and cost
GET /api/audit-log/stats      — Decision type breakdown
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Query

from src.domain.models.audit_log import PolicyDecision
from src.infrastructure.database.engine import AsyncSessionLocal
from src.infrastructure.repositories.sql_audit_log_repository import SqlAuditLogRepository
from src.interfaces.api.schemas import AuditLogEntryOut, CostSummaryOut

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["Telemetry"])


@router.get("/audit-log", response_model=List[AuditLogEntryOut], summary="Get audit log")
async def get_audit_log(
    limit: int = Query(100, ge=1, le=500),
    decision: Optional[str] = Query(None, description="Filter by decision type"),
    conversation_id: Optional[str] = Query(None),
):
    """
    Retrieve recent audit log entries.
    Filterable by decision type and conversation.
    """
    decision_filter = PolicyDecision(decision) if decision else None

    async with AsyncSessionLocal() as session:
        repo = SqlAuditLogRepository(session)
        if conversation_id:
            entries = await repo.get_by_conversation(conversation_id, limit=limit)
        else:
            entries = await repo.get_recent(limit=limit, decision_filter=decision_filter)

    return [AuditLogEntryOut(**e.to_dict()) for e in entries]


@router.get("/cost-summary", response_model=CostSummaryOut, summary="Token usage and cost summary")
async def get_cost_summary(
    conversation_id: Optional[str] = Query(None),
    since: Optional[str] = Query(None, description="ISO datetime string"),
):
    """
    Return aggregated token usage and estimated USD cost.
    Optionally scoped to a single conversation or time range.
    """
    since_dt = datetime.fromisoformat(since) if since else None

    async with AsyncSessionLocal() as session:
        repo = SqlAuditLogRepository(session)
        summary = await repo.get_token_usage_summary(
            conversation_id=conversation_id,
            since=since_dt,
        )

    return CostSummaryOut(**summary)


@router.get("/audit-log/stats", summary="Policy decision statistics")
async def get_audit_stats():
    """Return a count breakdown by policy decision type (for dashboard charts)."""
    async with AsyncSessionLocal() as session:
        from sqlalchemy import func, select
        from src.infrastructure.database.models import AuditLogORM

        result = await session.execute(
            select(
                AuditLogORM.policy_decision,
                func.count(AuditLogORM.id).label("count"),
            ).group_by(AuditLogORM.policy_decision)
        )
        rows = result.all()

    stats = {row.policy_decision: row.count for row in rows}
    total = sum(stats.values())

    return {
        "breakdown": stats,
        "total": total,
        "allowed_pct": round((stats.get("ALLOWED", 0) / total * 100) if total else 0, 1),
        "blocked_pct": round(((stats.get("BLOCKED", 0) + stats.get("VALIDATION_FAILED", 0) + stats.get("EXPIRED", 0)) / total * 100) if total else 0, 1),
    }
