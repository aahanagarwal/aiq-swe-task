"""
src/application/agent/llm_client.py

LLM Client Wrapper
-------------------
Thin, testable wrapper around the OpenAI Python SDK pointed at Groq's endpoint.

Groq provides an OpenAI-compatible REST API, so we use `openai.AsyncOpenAI`
with `base_url="https://api.groq.com/openai/v1"` and a Groq API key.

Responsibilities:
  - Manages the AsyncOpenAI client singleton (configured for Groq).
  - Converts discovered MCP tools into OpenAI's tool schema format.
  - Executes chat.completions.create() with proper error handling and retry logic.
  - Captures token usage for the cost dashboard.
  - Provides a clean interface so the AgentLoop never touches the SDK directly.
"""
from __future__ import annotations

import logging
import os
from typing import Any, List, Optional

from openai import AsyncOpenAI, RateLimitError, APIConnectionError
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from src.domain.models.token_usage import TokenUsage
from src.infrastructure.mcp.client_manager import DiscoveredTool

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Schema Conversion: MCP Tool → OpenAI Tool Format
# ---------------------------------------------------------------------------

def mcp_tool_to_openai(discovered: DiscoveredTool) -> dict[str, Any]:
    """
    Convert a DiscoveredTool (from MCP) to OpenAI's tool schema format.

    OpenAI expects:
    {
        "type": "function",
        "function": {
            "name": str,
            "description": str,
            "parameters": { "type": "object", "properties": {...} }
        }
    }
    """
    schema = discovered.input_schema

    # Ensure the schema is a proper JSON Schema object
    if not isinstance(schema, dict):
        schema = {"type": "object", "properties": {}}

    # OpenAI requires "type": "object" at the top level of parameters
    if schema.get("type") != "object":
        schema = {"type": "object", "properties": schema}

    def strip_defaults(obj: Any) -> Any:
        """Recursively remove 'default' keys from JSON schema."""
        if isinstance(obj, dict):
            return {k: strip_defaults(v) for k, v in obj.items() if k != "default"}
        elif isinstance(obj, list):
            return [strip_defaults(item) for item in obj]
        return obj

    clean_schema = strip_defaults(schema)

    return {
        "type": "function",
        "function": {
            "name": discovered.name,
            "description": discovered.description or f"Execute the {discovered.name} tool.",
            "parameters": clean_schema,
        },
    }


# Keep the old name as an alias so tool_registry.py keeps working without changes



# ---------------------------------------------------------------------------
# LLM Client
# ---------------------------------------------------------------------------

class LLMClient:
    """
    Async wrapper around openai.AsyncOpenAI configured to call Groq.

    Groq exposes an OpenAI-compatible endpoint at:
        https://api.groq.com/openai/v1

    Singleton: one client per process, shared across conversations.
    """

    def __init__(self) -> None:
        api_key = os.getenv("GROQ_API_KEY")
        if not api_key:
            raise ValueError(
                "GROQ_API_KEY environment variable is not set. "
                "Get a free key from https://console.groq.com/ and add it to your .env file."
            )
        self._client = AsyncOpenAI(
            api_key=api_key,
            base_url="https://api.groq.com/openai/v1",
        )
        self._model = os.getenv("LLM_MODEL", "llama-3.3-70b-versatile")
        self._max_tokens = int(os.getenv("LLM_MAX_TOKENS", "8192"))
        logger.info("LLMClient initialized: provider=Groq, model=%s", self._model)

    @property
    def model(self) -> str:
        return self._model

    @retry(
        retry=retry_if_exception_type((RateLimitError, APIConnectionError)),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=60),
        reraise=True,
    )
    async def create_message(
        self,
        messages: List[dict],
        tools: Optional[List[dict]] = None,
        system_prompt: Optional[str] = None,
        conversation_id: str = "",
        turn_number: int = 0,
    ):
        """
        Send a message to the Groq-hosted LLM and return the response + token usage.

        Args:
            messages: The conversation history in OpenAI message format.
            tools: List of available tools in OpenAI schema format.
            system_prompt: Optional system prompt override.
            conversation_id: For token usage attribution.
            turn_number: Which turn this is in the conversation.

        Returns:
            (ChatCompletion, TokenUsage) tuple.
        """
        # Build the full message list, injecting system prompt at the front
        full_messages: List[dict] = []
        if system_prompt:
            full_messages.append({"role": "system", "content": system_prompt})
        full_messages.extend(messages)

        kwargs: dict[str, Any] = {
            "model": self._model,
            "max_tokens": self._max_tokens,
            "messages": full_messages,
        }

        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        logger.debug(
            "LLM request: model=%s, messages=%d, tools=%d",
            self._model, len(full_messages), len(tools or [])
        )

        response = await self._client.chat.completions.create(**kwargs)

        # Capture token usage
        usage_data = response.usage
        usage = TokenUsage(
            conversation_id=conversation_id,
            model=self._model,
            input_tokens=usage_data.prompt_tokens if usage_data else 0,
            output_tokens=usage_data.completion_tokens if usage_data else 0,
            turn_number=turn_number,
        )

        logger.debug(
            "LLM response: finish_reason=%s, input_tokens=%d, output_tokens=%d",
            response.choices[0].finish_reason, usage.input_tokens, usage.output_tokens
        )

        return response, usage

    def extract_text(self, response) -> str:
        """Extract the text content from a chat completion response."""
        choice = response.choices[0]
        return choice.message.content or ""

    def extract_tool_uses(self, response) -> list[dict]:
        """Extract all tool_calls from a chat completion response."""
        choice = response.choices[0]
        tool_calls = choice.message.tool_calls
        if not tool_calls:
            return []
        return [
            {
                "id": tc.id,
                "name": tc.function.name,
                "input": __import__("json").loads(tc.function.arguments),
            }
            for tc in tool_calls
        ]

    def get_finish_reason(self, response) -> str:
        """Return the finish_reason string from the response."""
        return response.choices[0].finish_reason or ""
