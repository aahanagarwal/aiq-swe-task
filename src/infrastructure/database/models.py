"""
src/infrastructure/database/models.py

SQLAlchemy ORM Table Definitions
----------------------------------
Maps the domain entities to their persistence representation in SQLite.
These are ADAPTER models — they exist purely to satisfy the database.
Domain objects are reconstructed from these ORM rows by the repository adapters.

Note: We keep ORM models separate from domain models (no direct inheritance)
to preserve the DDD boundary — the domain must not know about persistence.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Shared declarative base for all ORM models."""
    pass


# ---------------------------------------------------------------------------
# Policy Rules Table
# ---------------------------------------------------------------------------

class PolicyRuleORM(Base):
    __tablename__ = "policy_rules"

    id = Column(String(36), primary_key=True)
    name = Column(String(200), nullable=False, default="")
    description = Column(Text, nullable=False, default="")
    rule_type = Column(String(30), nullable=False)
    tool_name = Column(String(200), nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)
    priority = Column(Integer, nullable=False, default=1)

    # Stored as JSON string — parsed by the repository adapter
    validation_config_json = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), nullable=False,
                        default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), nullable=False,
                        default=lambda: datetime.now(timezone.utc),
                        onupdate=lambda: datetime.now(timezone.utc))

    @property
    def validation_config(self) -> dict | None:
        if self.validation_config_json:
            return json.loads(self.validation_config_json)
        return None

    @validation_config.setter
    def validation_config(self, value: dict | None) -> None:
        self.validation_config_json = json.dumps(value) if value else None


# ---------------------------------------------------------------------------
# Audit Log Table
# ---------------------------------------------------------------------------

class AuditLogORM(Base):
    __tablename__ = "audit_log"

    id = Column(String(36), primary_key=True)
    conversation_id = Column(String(36), nullable=False, index=True)
    tool_name = Column(String(200), nullable=False)
    server_id = Column(String(100), nullable=False, default="")
    arguments_json = Column(Text, nullable=False, default="{}")
    policy_decision = Column(String(30), nullable=False)
    rule_applied = Column(String(200), nullable=True)
    rule_id = Column(String(36), nullable=True)
    rejection_reason = Column(Text, nullable=True)
    execution_result_json = Column(Text, nullable=True)
    execution_error = Column(Text, nullable=True)
    duration_ms = Column(Integer, nullable=False, default=0)
    timestamp = Column(DateTime(timezone=True), nullable=False,
                       default=lambda: datetime.now(timezone.utc), index=True)

    @property
    def arguments(self) -> dict:
        return json.loads(self.arguments_json or "{}")

    @arguments.setter
    def arguments(self, value: dict) -> None:
        self.arguments_json = json.dumps(value)

    @property
    def execution_result(self) -> dict | None:
        if self.execution_result_json:
            return json.loads(self.execution_result_json)
        return None

    @execution_result.setter
    def execution_result(self, value: dict | None) -> None:
        self.execution_result_json = json.dumps(value) if value else None


# ---------------------------------------------------------------------------
# Token Usage Table
# ---------------------------------------------------------------------------

class TokenUsageORM(Base):
    __tablename__ = "token_usage"

    id = Column(String(36), primary_key=True)
    conversation_id = Column(String(36), nullable=False, index=True)
    model = Column(String(100), nullable=False)
    input_tokens = Column(Integer, nullable=False, default=0)
    output_tokens = Column(Integer, nullable=False, default=0)
    turn_number = Column(Integer, nullable=False, default=0)
    timestamp = Column(DateTime(timezone=True), nullable=False,
                       default=lambda: datetime.now(timezone.utc))


# ---------------------------------------------------------------------------
# Pending Approvals Table
# ---------------------------------------------------------------------------

class PendingApprovalORM(Base):
    """
    Tracks tool calls that are awaiting human approval.
    The AgentLoop polls/waits on this table via asyncio events.
    """
    __tablename__ = "pending_approvals"

    id = Column(String(36), primary_key=True)
    audit_log_id = Column(String(36), nullable=False)
    conversation_id = Column(String(36), nullable=False, index=True)
    tool_name = Column(String(200), nullable=False)
    server_id = Column(String(100), nullable=False, default="")
    arguments_json = Column(Text, nullable=False, default="{}")
    rule_name = Column(String(200), nullable=False, default="")
    rule_id = Column(String(36), nullable=False, default="")

    # Decision tracking
    status = Column(String(20), nullable=False, default="pending")
    # 'pending' | 'approved' | 'rejected' | 'timeout'
    admin_comment = Column(Text, nullable=True)
    decided_at = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(DateTime(timezone=True), nullable=False,
                        default=lambda: datetime.now(timezone.utc))

    @property
    def arguments(self) -> dict:
        return json.loads(self.arguments_json or "{}")

    @arguments.setter
    def arguments(self, value: dict) -> None:
        self.arguments_json = json.dumps(value)
