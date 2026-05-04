"""
src/interfaces/api/routers/agent.py

Agent Router
-------------
Handles chat interactions with the agent.

POST /api/chat      — Send a message, get a response + execution trace
GET  /api/tools     — List all dynamically discovered tools
GET  /api/conversations — List active conversations
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from fastapi import Request as FastAPIRequest
from fastapi.responses import StreamingResponse

from src.interfaces.api.schemas import (
    ChatRequest,
    ChatResponse,
    AgentEventOut,
    DiscoveredToolOut,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["Agent"])


def get_conversation_service(request: FastAPIRequest):
    return request.app.state.conversation_service


def get_tool_registry(request: FastAPIRequest):
    return request.app.state.tool_registry


@router.post("/chat", response_model=ChatResponse, summary="Send a message to the agent")
async def chat(
    body: ChatRequest,
    conv_service=Depends(get_conversation_service),
):
    """
    Send a user message to the guarded agent and receive a response.

    The agent will:
    1. Send the message to the LLM.
    2. Intercept any tool calls through the Policy Engine.
    3. Execute allowed tools via MCP.
    4. Return the final response and a full execution trace.
    """
    try:
        turn_result = await conv_service.chat(
            user_message=body.message,
            conversation_id=body.conversation_id,
        )
    except Exception as exc:
        logger.exception("Chat error: %s", exc)
        raise HTTPException(status_code=500, detail=f"Agent error: {exc}")

    # Aggregate token usage
    total_input = sum(u.input_tokens for u in turn_result.token_usages)
    total_output = sum(u.output_tokens for u in turn_result.token_usages)
    total_cost = sum(u.estimated_cost_usd for u in turn_result.token_usages)

    return ChatResponse(
        conversation_id=turn_result.conversation_id,
        response=turn_result.final_response,
        events=[AgentEventOut.from_event(e) for e in turn_result.events],
        total_tool_calls=turn_result.total_tool_calls,
        blocked_calls=turn_result.blocked_calls,
        pending_approvals=turn_result.pending_approvals,
        input_tokens=total_input,
        output_tokens=total_output,
        estimated_cost_usd=total_cost,
    )


@router.post("/chat/stream", summary="Stream a chat conversation via SSE")
async def chat_stream(
    body: ChatRequest,
    conv_service=Depends(get_conversation_service),
):
    """
    Stream the agent's execution trace and final response in real-time.
    Uses Server-Sent Events (SSE).
    """
    queue = asyncio.Queue()

    async def event_callback(evt):
        out = AgentEventOut.from_event(evt)
        await queue.put({"type": "event", "data": out.model_dump(mode="json")})

    async def run_chat():
        try:
            turn_result = await conv_service.chat(
                user_message=body.message,
                conversation_id=body.conversation_id,
                event_callback=event_callback,
            )
            # Aggregate token usage
            total_input = sum(u.input_tokens for u in turn_result.token_usages)
            total_output = sum(u.output_tokens for u in turn_result.token_usages)
            total_cost = sum(u.estimated_cost_usd for u in turn_result.token_usages)
            
            final_resp = ChatResponse(
                conversation_id=turn_result.conversation_id,
                response=turn_result.final_response,
                events=[], # Not needed in the final response since they were streamed
                total_tool_calls=turn_result.total_tool_calls,
                blocked_calls=turn_result.blocked_calls,
                pending_approvals=turn_result.pending_approvals,
                input_tokens=total_input,
                output_tokens=total_output,
                estimated_cost_usd=total_cost,
            )
            await queue.put({"type": "final", "data": final_resp.model_dump(mode="json")})
        except Exception as exc:
            logger.exception("Chat stream error: %s", exc)
            await queue.put({"type": "error", "data": str(exc)})
        finally:
            await queue.put(None) # Signal completion

    async def event_generator():
        task = asyncio.create_task(run_chat())
        while True:
            item = await queue.get()
            if item is None:
                break
            yield f"data: {json.dumps(item)}\n\n"
            
        await task

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.get("/tools", response_model=List[DiscoveredToolOut], summary="List all available tools")
async def list_tools(
    tool_registry=Depends(get_tool_registry),
):
    """Return all dynamically discovered MCP tools."""
    tools = tool_registry.get_discovered_tools()
    return [
        DiscoveredToolOut(
            name=dt.name,
            description=dt.description,
            server_id=dt.server_id,
            display_name=dt.display_name,
            input_schema=dt.input_schema,
        )
        for dt in tools
    ]


@router.get("/conversations", summary="List active conversations")
async def list_conversations(
    conv_service=Depends(get_conversation_service),
):
    """Return all active conversation IDs."""
    return {"conversations": conv_service.list_conversations()}
