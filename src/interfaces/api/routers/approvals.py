"""
src/interfaces/api/routers/approvals.py

Approvals Router
-----------------
Manages human-in-the-loop approval flows.

GET  /api/approvals/pending      — List all pending approval requests
POST /api/approvals/{id}/approve — Approve a tool call
POST /api/approvals/{id}/reject  — Reject a tool call
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException
from typing import List

from src.application.services.approval_service import ApprovalService
from src.interfaces.api.schemas import ApprovalDecisionRequest, ApprovalOut

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/approvals", tags=["Approvals"])

_approval_service = ApprovalService()


@router.get("/pending", response_model=List[ApprovalOut], summary="List pending approvals")
async def list_pending_approvals():
    """
    Return all tool calls currently awaiting admin approval.
    Poll this endpoint to check for new requests (or use the Streamlit dashboard).
    """
    return await _approval_service.list_pending()


@router.post("/{approval_id}/approve", response_model=ApprovalOut, summary="Approve a tool call")
async def approve(approval_id: str, body: ApprovalDecisionRequest):
    """
    Approve a pending tool call.
    The waiting agent loop is signaled immediately — execution resumes within seconds.
    """
    result = await _approval_service.approve(approval_id, body.admin_comment)
    if result is None:
        raise HTTPException(
            status_code=404,
            detail=f"Approval {approval_id} not found or already decided."
        )
    logger.info("Admin approved tool call: %s", approval_id)
    return result


@router.post("/{approval_id}/reject", response_model=ApprovalOut, summary="Reject a tool call")
async def reject(approval_id: str, body: ApprovalDecisionRequest):
    """
    Reject a pending tool call.
    The agent receives a rejection message and can pivot its strategy.
    """
    result = await _approval_service.reject(approval_id, body.admin_comment)
    if result is None:
        raise HTTPException(
            status_code=404,
            detail=f"Approval {approval_id} not found or already decided."
        )
    logger.info("Admin rejected tool call: %s", approval_id)
    return result
