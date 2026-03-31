"""
Events routes — system event timeline.
"""

from typing import Optional

import structlog
from fastapi import APIRouter, Depends, Query

from app.auth.dependencies import get_current_user
from app.database import get_collection, COLLECTIONS
from app.models.event import EventResponse, EventType

logger = structlog.get_logger(__name__)
router = APIRouter(prefix="/api/events", tags=["events"])


@router.get("", response_model=list[EventResponse])
async def list_events(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    event_type: Optional[EventType] = None,
    severity: Optional[str] = None,
    user: dict = Depends(get_current_user),
):
    """List system events with optional filtering.

    Args:
        skip: Pagination offset.
        limit: Max results to return.
        event_type: Optional filter by event type.
        severity: Optional filter by severity level.
        user: Authenticated user (injected).

    Returns:
        List of events, newest first.
    """
    events = get_collection(COLLECTIONS["events"])

    query_filter = {}
    if event_type:
        query_filter["event_type"] = event_type.value
    if severity:
        query_filter["severity"] = severity

    cursor = events.find(query_filter).sort("created_at", -1).skip(skip).limit(limit)
    result = []
    async for doc in cursor:
        doc["_id"] = str(doc["_id"])
        result.append(EventResponse(
            id=doc["_id"],
            event_type=doc["event_type"],
            severity=doc["severity"],
            title=doc["title"],
            description=doc.get("description", ""),
            metadata=doc.get("metadata", {}),
            user_id=doc.get("user_id"),
            created_at=doc["created_at"],
        ))

    return result
