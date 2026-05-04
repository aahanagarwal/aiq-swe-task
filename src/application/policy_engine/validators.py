"""
src/application/policy_engine/validators.py

Input Validators
-----------------
Stateless validation functions for INPUT_VALIDATION policy rules.

Each validator receives the tool arguments dict and a ValidationConfig,
and returns a (passed: bool, reason: str) tuple.

Design: validators are pure functions — no side effects, no DB calls,
easy to unit test in isolation.
"""
from __future__ import annotations

import re
from typing import Any

from src.domain.models.policy import ValidationConfig


def validate_input(
    arguments: dict[str, Any],
    config: ValidationConfig,
) -> tuple[bool, str]:
    """
    Top-level dispatcher: routes to the appropriate sub-validator
    based on what the ValidationConfig specifies.

    Returns (True, "") on pass, (False, reason) on failure.
    """
    # If an argument name is specified, validate only that argument.
    # Otherwise, apply the check to all string arguments.
    if config.argument_name:
        value = arguments.get(config.argument_name)
        return _validate_single_value(value, config.argument_name, config)
    else:
        # Apply to all values in the arguments dict
        for key, value in arguments.items():
            passed, reason = _validate_single_value(value, key, config)
            if not passed:
                return False, reason
        return True, ""


def _validate_single_value(
    value: Any,
    key: str,
    config: ValidationConfig,
) -> tuple[bool, str]:
    """Validate a single argument value against the config."""

    # --- Regex validation ---
    if config.regex_pattern is not None:
        if not isinstance(value, str):
            return (
                False,
                config.error_message or f"Argument '{key}' must be a string for regex validation.",
            )
        if not re.fullmatch(config.regex_pattern, str(value)):
            return (
                False,
                config.error_message or (
                    f"Argument '{key}' value '{value}' does not match "
                    f"required pattern '{config.regex_pattern}'."
                ),
            )

    # --- Numeric upper boundary ---
    if config.max_value is not None:
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            return (
                False,
                f"Argument '{key}' must be numeric for max_value validation. Got: {value!r}",
            )
        if numeric > config.max_value:
            return (
                False,
                config.error_message or (
                    f"Argument '{key}' value {numeric} exceeds maximum allowed "
                    f"value of {config.max_value}."
                ),
            )

    # --- Numeric lower boundary ---
    if config.min_value is not None:
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            return (
                False,
                f"Argument '{key}' must be numeric for min_value validation. Got: {value!r}",
            )
        if numeric < config.min_value:
            return (
                False,
                config.error_message or (
                    f"Argument '{key}' value {numeric} is below minimum allowed "
                    f"value of {config.min_value}."
                ),
            )

    return True, ""
