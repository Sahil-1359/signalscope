"""
Audit log viewer routes.
"""

from typing import Optional

import structlog
from bson import ObjectId
from fastapi import APIRouter, Depends, Query

from app.auth.dependencies import get_current_user
from app.database import get_collection, COLLECTIONS
from app.models.audit_log import AuditLogResponse

logger = structlog.get_logger(__name__)
router = APIRouter(prefix="/api/audit", tags=["audit"])


@router.get("/logs", response_model=list[AuditLogResponse])
async def list_audit_logs(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    action: Optional[str] = None,
    user: dict = Depends(get_current_user),
):
    """List audit logs with optional filtering.

    Args:
        skip: Number of records to skip (pagination).
        limit: Maximum records to return.
        action: Optional filter by action type.
        user: Authenticated user (injected).

    Returns:
        List of audit log entries, newest first.
    """
    audit = get_collection(COLLECTIONS["audit_logs"])

    query_filter = {}
    if action:
        query_filter["action"] = action

    cursor = audit.find(query_filter).sort("created_at", -1).skip(skip).limit(limit)
    logs = []
    async for doc in cursor:
        doc["_id"] = str(doc["_id"])
        logs.append(AuditLogResponse(
            id=doc["_id"],
            action=doc["action"],
            user_id=doc.get("user_id"),
            resource_type=doc.get("resource_type", ""),
            resource_id=doc.get("resource_id", ""),
            details=doc.get("details", ""),
            ip_address=doc.get("ip_address", ""),
            created_at=doc["created_at"],
        ))

    return logs
