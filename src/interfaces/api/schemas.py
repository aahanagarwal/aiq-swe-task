"""
src/interfaces/api/schemas.py

Pydantic Request/Response Schemas
------------------------------------
Defines the API contract for the FastAPI backend.
All external data flows through these schemas — they validate input
and serialize output, keeping the domain objects internal.

Design: Request schemas are lean (only what's needed). Response schemas
are more detailed to give the dashboard rich information.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Chat / Agent
# ---------------------------------------------------------------------------

class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=10000)
    conversation_id: Optional[str] = Field(None, description="Continue existing conversation")

    model_config = {"json_schema_extra": {
        "example": {
            "message": "List all running cloud instances",
            "conversation_id": None,
        }
    }}


class AgentEventOut(BaseModel):
    event_type: str
    content: Any = None
    tool_name: Optional[str] = None
    policy_decision: Optional[str] = None
    timestamp: float

    @classmethod
    def from_event(cls, event: Any) -> "AgentEventOut":
        return cls(
            event_type=event.event_type,
            content=event.content,
            tool_name=event.tool_name,
            policy_decision=event.policy_decision,
            timestamp=event.timestamp,
        )


class ChatResponse(BaseModel):
    conversation_id: str
    response: str
    events: List[AgentEventOut] = []
    total_tool_calls: int = 0
    blocked_calls: int = 0
    pending_approvals: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: float = 0.0


# ---------------------------------------------------------------------------
# Policy Rules
# ---------------------------------------------------------------------------

class ValidationConfigIn(BaseModel):
    regex_pattern: Optional[str] = None
    argument_name: Optional[str] = None
    max_value: Optional[float] = None
    min_value: Optional[float] = None
    error_message: str = "Input validation failed."


class CreatePolicyRuleRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str = ""
    rule_type: str = Field(..., pattern="^(BLOCK|HUMAN_APPROVAL|INPUT_VALIDATION)$")
    tool_name: str = Field(..., min_length=1, max_length=200)
    is_active: bool = True
    validation_config: Optional[ValidationConfigIn] = None

    model_config = {"json_schema_extra": {
        "example": {
            "name": "Block drop_table",
            "description": "Prevent agent from dropping database tables",
            "rule_type": "BLOCK",
            "tool_name": "drop_table",
            "is_active": True,
        }
    }}


class UpdatePolicyRuleRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    is_active: Optional[bool] = None
    validation_config: Optional[ValidationConfigIn] = None


class PolicyRuleOut(BaseModel):
    id: str
    name: str
    description: str
    rule_type: str
    tool_name: str
    is_active: bool
    priority: int
    validation_config: Optional[Dict[str, Any]] = None
    created_at: str
    updated_at: str


# ---------------------------------------------------------------------------
# Approvals
# ---------------------------------------------------------------------------

class ApprovalDecisionRequest(BaseModel):
    admin_comment: str = ""


class ApprovalOut(BaseModel):
    id: str
    audit_log_id: str
    conversation_id: str
    tool_name: str
    server_id: str
    arguments: Dict[str, Any]
    rule_name: str
    rule_id: str
    status: str
    admin_comment: Optional[str] = None
    decided_at: Optional[str] = None
    created_at: str


# ---------------------------------------------------------------------------
# Audit Log
# ---------------------------------------------------------------------------

class AuditLogEntryOut(BaseModel):
    id: str
    conversation_id: str
    tool_name: str
    server_id: str
    arguments: Dict[str, Any]
    policy_decision: str
    rule_applied: Optional[str] = None
    rule_id: Optional[str] = None
    rejection_reason: Optional[str] = None
    execution_result: Optional[Dict[str, Any]] = None
    execution_error: Optional[str] = None
    duration_ms: int
    timestamp: str


# ---------------------------------------------------------------------------
# Telemetry / Cost
# ---------------------------------------------------------------------------

class CostSummaryOut(BaseModel):
    total_input_tokens: int
    total_output_tokens: int
    total_tokens: int
    total_calls: int
    estimated_cost_usd: float
    model: str


# ---------------------------------------------------------------------------
# Tool Discovery
# ---------------------------------------------------------------------------

class DiscoveredToolOut(BaseModel):
    name: str
    description: str
    server_id: str
    display_name: str
    input_schema: Dict[str, Any]
