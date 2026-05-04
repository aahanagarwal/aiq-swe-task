"""
src/domain/repositories/policy_repository.py

Abstract Repository: PolicyRuleRepository
------------------------------------------
Defines the port (interface) that the domain requires for persisting and
retrieving PolicyRule aggregates.

The concrete adapter (SqlPolicyRepository) lives in the infrastructure layer
and implements this interface against SQLite via SQLAlchemy.

This inversion of control keeps domain logic free of database details,
enabling easy testing with in-memory implementations.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import List, Optional

from src.domain.models.policy import PolicyRule


class AbstractPolicyRepository(ABC):
    """Port: persistence contract for PolicyRule aggregates."""

    @abstractmethod
    async def get_all(self) -> List[PolicyRule]:
        """Return every rule (active and inactive)."""
        ...

    @abstractmethod
    async def get_active(self) -> List[PolicyRule]:
        """Return only active rules, ordered by priority ascending."""
        ...

    @abstractmethod
    async def get_by_id(self, rule_id: str) -> Optional[PolicyRule]:
        """Retrieve a single rule by its UUID."""
        ...

    @abstractmethod
    async def get_by_tool(self, tool_name: str) -> List[PolicyRule]:
        """Return all active rules that match a specific tool name."""
        ...

    @abstractmethod
    async def save(self, rule: PolicyRule) -> PolicyRule:
        """Persist a new or updated rule. Returns the saved aggregate."""
        ...

    @abstractmethod
    async def delete(self, rule_id: str) -> bool:
        """Delete a rule by ID. Returns True if deleted, False if not found."""
        ...
