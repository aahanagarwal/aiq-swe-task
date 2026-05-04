"""
src/application/services/conversation_service.py

ConversationService — Application Service
-------------------------------------------
Orchestrates a full conversation turn by coordinating the AgentLoop,
persisting results, and maintaining conversation history in memory.

This is the "facade" that the FastAPI router calls. It hides all the
complexity of the agent internals behind a clean, simple interface.

Design: Conversation history is kept in a process-level dict (keyed by
conversation_id). For production, this should be moved to Redis or DB,
but for this system SQLite-based persistence of audit logs + a simple
history dict is sufficient.
"""
from __future__ import annotations

import logging
import uuid
from typing import Any, Dict, List, Optional

from src.application.agent.agent_loop import AgentLoop, AgentTurnResult

logger = logging.getLogger(__name__)

# In-process conversation history store
# Format: { conversation_id: List[dict] } where each dict is an OpenAI message
_HISTORY: Dict[str, List[dict]] = {}


class ConversationService:
    """
    Application service that manages conversation sessions.

    Injected dependencies:
      - AgentLoop: handles the actual LLM + tool loop
    """

    def __init__(self, agent_loop: AgentLoop) -> None:
        self._agent = agent_loop

    async def chat(
        self,
        user_message: str,
        conversation_id: Optional[str] = None,
        event_callback: Optional[Any] = None,
    ) -> AgentTurnResult:
        """
        Process a user message and return the agent's response.

        Args:
            user_message: The user's input text.
            conversation_id: Existing conversation to continue, or None to start new.

        Returns:
            AgentTurnResult with the response and full execution trace.
        """
        if conversation_id is None:
            conversation_id = str(uuid.uuid4())
            logger.info("Starting new conversation: %s", conversation_id)

        history = _HISTORY.get(conversation_id, [])

        # Run the agent
        turn_result = await self._agent.run(
            user_message=user_message,
            conversation_id=conversation_id,
            message_history=history,
            event_callback=event_callback,
        )

        # Update history with the new turn
        # OpenAI expects: system + user/assistant message alternating
        history.append({"role": "user", "content": user_message})
        history.append({"role": "assistant", "content": turn_result.final_response})
        _HISTORY[conversation_id] = history

        return turn_result

    def get_history(self, conversation_id: str) -> List[dict]:
        """Return the raw message history for a conversation."""
        return list(_HISTORY.get(conversation_id, []))

    def list_conversations(self) -> List[str]:
        """Return all active conversation IDs."""
        return list(_HISTORY.keys())

    def clear_conversation(self, conversation_id: str) -> bool:
        """Clear the history for a conversation."""
        if conversation_id in _HISTORY:
            del _HISTORY[conversation_id]
            return True
        return False
