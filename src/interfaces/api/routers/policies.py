"""
src/interfaces/api/routers/policies.py

Policy Rules Router
--------------------
CRUD endpoints for managing guardrail rules.

GET    /api/policies        — List all rules
POST   /api/policies        — Create a new rule
PATCH  /api/policies/{id}   — Update / toggle a rule
DELETE /api/policies/{id}   — Delete a rule

Every write operation invalidates the PolicyEngine cache to ensure
instant propagation — the NEXT tool call will use the updated rules.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, HTTPException
from fastapi import Request as FastAPIRequest

from src.application.policy_engine.engine import PolicyEngine
from src.domain.models.policy import PolicyRule, RuleType, ValidationConfig
from src.infrastructure.database.engine import AsyncSessionLocal
from src.infrastructure.repositories.sql_policy_repository import SqlPolicyRepository
from src.interfaces.api.schemas import (
    CreatePolicyRuleRequest,
    PolicyRuleOut,
    UpdatePolicyRuleRequest,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/policies", tags=["Policies"])


async def _get_repo():
    """Dependency: yield a policy repository bound to a fresh session."""
    async with AsyncSessionLocal() as session:
        yield SqlPolicyRepository(session)


@router.get("", response_model=List[PolicyRuleOut], summary="List all policy rules")
async def list_policies():
    """Return all policy rules (active and inactive), ordered by priority."""
    async with AsyncSessionLocal() as session:
        repo = SqlPolicyRepository(session)
        rules = await repo.get_all()
        return [PolicyRuleOut(**r.to_dict()) for r in rules]


@router.post("", response_model=PolicyRuleOut, status_code=201, summary="Create a new policy rule")
async def create_policy(body: CreatePolicyRuleRequest):
    """
    Create a new guardrail rule.
    The rule takes effect on the very next tool call (cache is invalidated).
    """
    validation_config = None
    if body.rule_type == "INPUT_VALIDATION":
        if body.validation_config is None:
            raise HTTPException(
                status_code=422,
                detail="INPUT_VALIDATION rules require a validation_config."
            )
        validation_config = ValidationConfig(
            regex_pattern=body.validation_config.regex_pattern,
            argument_name=body.validation_config.argument_name,
            max_value=body.validation_config.max_value,
            min_value=body.validation_config.min_value,
            error_message=body.validation_config.error_message,
        )

    try:
        rule = PolicyRule(
            id=str(uuid.uuid4()),
            name=body.name,
            description=body.description,
            rule_type=RuleType(body.rule_type),
            tool_name=body.tool_name,
            is_active=body.is_active,
            validation_config=validation_config,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    async with AsyncSessionLocal() as session:
        repo = SqlPolicyRepository(session)
        saved = await repo.save(rule)
        await session.commit()

    # Invalidate the policy cache — next tool call reads fresh rules from DB
    PolicyEngine.invalidate_cache()
    logger.info("Created policy rule: %s (%s)", rule.name, rule.id)

    return PolicyRuleOut(**saved.to_dict())


@router.patch("/{rule_id}", response_model=PolicyRuleOut, summary="Update or toggle a policy rule")
async def update_policy(rule_id: str, body: UpdatePolicyRuleRequest):
    """
    Update an existing rule. Supports partial updates.
    Toggling `is_active` enables/disables the rule without deletion.
    """
    async with AsyncSessionLocal() as session:
        repo = SqlPolicyRepository(session)
        rule = await repo.get_by_id(rule_id)
        if rule is None:
            raise HTTPException(status_code=404, detail=f"Rule {rule_id} not found.")

        if body.name is not None:
            rule.name = body.name
        if body.description is not None:
            rule.description = body.description
        if body.is_active is not None:
            rule.is_active = body.is_active
        if body.validation_config is not None:
            rule.validation_config = ValidationConfig(
                regex_pattern=body.validation_config.regex_pattern,
                argument_name=body.validation_config.argument_name,
                max_value=body.validation_config.max_value,
                min_value=body.validation_config.min_value,
                error_message=body.validation_config.error_message,
            )
        rule.updated_at = datetime.now(timezone.utc)

        saved = await repo.save(rule)
        await session.commit()

    PolicyEngine.invalidate_cache()
    logger.info("Updated policy rule: %s", rule_id)
    return PolicyRuleOut(**saved.to_dict())


@router.delete("/{rule_id}", status_code=204, summary="Delete a policy rule")
async def delete_policy(rule_id: str):
    """Permanently delete a rule. Consider toggling is_active instead for soft-disable."""
    async with AsyncSessionLocal() as session:
        repo = SqlPolicyRepository(session)
        deleted = await repo.delete(rule_id)
        if not deleted:
            raise HTTPException(status_code=404, detail=f"Rule {rule_id} not found.")
        await session.commit()

    PolicyEngine.invalidate_cache()
    logger.info("Deleted policy rule: %s", rule_id)
