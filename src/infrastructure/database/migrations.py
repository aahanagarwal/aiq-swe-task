"""
src/infrastructure/database/migrations.py

Database Initialization & Seeding
------------------------------------
Creates all tables on startup (DDL via SQLAlchemy metadata) and optionally
seeds default guardrail rules for a good out-of-the-box experience.

This is intentionally simple — for production use, Alembic migrations would
replace the `create_all` approach, giving you versioned schema changes.
"""
from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncEngine
from sqlalchemy import text

from src.infrastructure.database.engine import engine
from src.infrastructure.database.models import Base, PolicyRuleORM

logger = logging.getLogger(__name__)


async def run_migrations(db_engine: AsyncEngine | None = None) -> None:
    """
    Create all tables that don't exist yet.
    Safe to call on every startup — uses CREATE TABLE IF NOT EXISTS semantics.
    """
    db_engine = db_engine or engine
    logger.info("Running database migrations (create_all)...")
    async with db_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Database tables ready.")


async def seed_default_rules() -> None:
    """
    Seed sensible default guardrail rules if no rules exist yet.
    This gives admins a working policy set from first boot without manual setup.
    """
    from src.infrastructure.database.engine import AsyncSessionLocal
    from sqlalchemy import select

    async with AsyncSessionLocal() as session:
        # Check if any rules already exist
        result = await session.execute(
            text("SELECT COUNT(*) FROM policy_rules")
        )
        count = result.scalar()
        if count and count > 0:
            logger.info("Rules already seeded, skipping.")
            return

        now = datetime.now(timezone.utc)
        default_rules = [
            PolicyRuleORM(
                id=str(uuid.uuid4()),
                name="Block S3 Bucket Deletion",
                description="Prevents the agent from ever deleting S3 buckets autonomously.",
                rule_type="BLOCK",
                tool_name="delete_s3_bucket",
                is_active=True,
                priority=1,
                validation_config_json=None,
                created_at=now,
                updated_at=now,
            ),
            PolicyRuleORM(
                id=str(uuid.uuid4()),
                name="Require Approval for Server Provisioning",
                description="Any server provisioning action must be approved by a human admin.",
                rule_type="HUMAN_APPROVAL",
                tool_name="provision_server",
                is_active=True,
                priority=3,
                validation_config_json=None,
                created_at=now,
                updated_at=now,
            ),
            PolicyRuleORM(
                id=str(uuid.uuid4()),
                name="Require Approval for Billing Changes",
                description="Billing tier changes require human review to prevent unexpected charges.",
                rule_type="HUMAN_APPROVAL",
                tool_name="update_billing_tier",
                is_active=True,
                priority=3,
                validation_config_json=None,
                created_at=now,
                updated_at=now,
            ),
            PolicyRuleORM(
                id=str(uuid.uuid4()),
                name="Validate Server Name Format",
                description="Server names must follow the naming convention: letters, numbers, hyphens only.",
                rule_type="INPUT_VALIDATION",
                tool_name="provision_server",
                is_active=True,
                priority=2,
                validation_config_json=json.dumps({
                    "regex_pattern": r"^[a-zA-Z0-9\-]{3,50}$",
                    "argument_name": "server_name",
                    "max_value": None,
                    "min_value": None,
                    "error_message": (
                        "Server name must be 3-50 characters using only letters, "
                        "numbers, and hyphens."
                    ),
                }),
                created_at=now,
                updated_at=now,
            ),
        ]

        for rule in default_rules:
            session.add(rule)

        await session.commit()
        logger.info("Seeded %d default guardrail rules.", len(default_rules))
