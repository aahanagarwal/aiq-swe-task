"""
src/infrastructure/repositories/sql_policy_repository.py

Adapter: SqlPolicyRepository
------------------------------
Concrete SQLAlchemy implementation of the AbstractPolicyRepository port.
Translates between ORM rows and domain aggregates (PolicyRule).

This adapter is the ONLY place in the codebase that knows both about
SQLAlchemy AND about the PolicyRule domain model.
"""
from __future__ import annotations

import json
import logging
from typing import List, Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.models.policy import PolicyRule, RuleType, ValidationConfig
from src.domain.repositories.policy_repository import AbstractPolicyRepository
from src.infrastructure.database.models import PolicyRuleORM

logger = logging.getLogger(__name__)


class SqlPolicyRepository(AbstractPolicyRepository):
    """
    SQLite-backed implementation of the policy rule repository.

    The session is injected at construction time, following the Unit of Work
    pattern — the caller controls transaction boundaries.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ------------------------------------------------------------------
    # ORM ↔ Domain mapping helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _to_domain(orm: PolicyRuleORM) -> PolicyRule:
        """Convert an ORM row to a domain aggregate."""
        validation_config = None
        if orm.validation_config_json:
            cfg = json.loads(orm.validation_config_json)
            validation_config = ValidationConfig(
                regex_pattern=cfg.get("regex_pattern"),
                argument_name=cfg.get("argument_name"),
                max_value=cfg.get("max_value"),
                min_value=cfg.get("min_value"),
                error_message=cfg.get("error_message", "Input validation failed."),
            )

        rule = PolicyRule.__new__(PolicyRule)  # bypass __post_init__ for reconstruction
        rule.id = orm.id
        rule.name = orm.name
        rule.description = orm.description
        rule.rule_type = RuleType(orm.rule_type)
        rule.tool_name = orm.tool_name
        rule.is_active = orm.is_active
        rule.priority = orm.priority
        rule.validation_config = validation_config
        rule.created_at = orm.created_at
        rule.updated_at = orm.updated_at
        return rule

    @staticmethod
    def _to_orm(rule: PolicyRule) -> PolicyRuleORM:
        """Convert a domain aggregate to an ORM row."""
        cfg_json = None
        if rule.validation_config:
            cfg_json = json.dumps({
                "regex_pattern": rule.validation_config.regex_pattern,
                "argument_name": rule.validation_config.argument_name,
                "max_value": rule.validation_config.max_value,
                "min_value": rule.validation_config.min_value,
                "error_message": rule.validation_config.error_message,
            })

        return PolicyRuleORM(
            id=rule.id,
            name=rule.name,
            description=rule.description,
            rule_type=rule.rule_type.value,
            tool_name=rule.tool_name,
            is_active=rule.is_active,
            priority=rule.priority,
            validation_config_json=cfg_json,
            created_at=rule.created_at,
            updated_at=rule.updated_at,
        )

    # ------------------------------------------------------------------
    # Repository interface implementation
    # ------------------------------------------------------------------

    async def get_all(self) -> List[PolicyRule]:
        result = await self._session.execute(
            select(PolicyRuleORM).order_by(PolicyRuleORM.priority, PolicyRuleORM.created_at)
        )
        return [self._to_domain(row) for row in result.scalars().all()]

    async def get_active(self) -> List[PolicyRule]:
        result = await self._session.execute(
            select(PolicyRuleORM)
            .where(PolicyRuleORM.is_active == True)  # noqa: E712
            .order_by(PolicyRuleORM.priority)
        )
        return [self._to_domain(row) for row in result.scalars().all()]

    async def get_by_id(self, rule_id: str) -> Optional[PolicyRule]:
        result = await self._session.execute(
            select(PolicyRuleORM).where(PolicyRuleORM.id == rule_id)
        )
        orm = result.scalar_one_or_none()
        return self._to_domain(orm) if orm else None

    async def get_by_tool(self, tool_name: str) -> List[PolicyRule]:
        result = await self._session.execute(
            select(PolicyRuleORM)
            .where(
                PolicyRuleORM.is_active == True,  # noqa: E712
                PolicyRuleORM.tool_name.in_([tool_name, "*"]),
            )
            .order_by(PolicyRuleORM.priority)
        )
        return [self._to_domain(row) for row in result.scalars().all()]

    async def save(self, rule: PolicyRule) -> PolicyRule:
        """Upsert: merge if ID exists, otherwise add."""
        orm = self._to_orm(rule)
        merged = await self._session.merge(orm)
        await self._session.flush()
        logger.debug("Saved policy rule: %s (%s)", rule.name, rule.id)
        return self._to_domain(merged)

    async def delete(self, rule_id: str) -> bool:
        result = await self._session.execute(
            select(PolicyRuleORM).where(PolicyRuleORM.id == rule_id)
        )
        orm = result.scalar_one_or_none()
        if orm is None:
            return False
        await self._session.delete(orm)
        await self._session.flush()
        logger.debug("Deleted policy rule: %s", rule_id)
        return True
