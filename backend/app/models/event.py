"""
Event model — represents system events for monitoring.
"""

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class EventType(str, Enum):
    SOURCE_ADDED = "source_added"
    DOCUMENT_INGESTED = "document_ingested"
    DOCUMENT_PROCESSED = "document_processed"
    QUERY_EXECUTED = "query_executed"
    REPORT_GENERATED = "report_generated"
    EVAL_COMPLETED = "eval_completed"
    ERROR = "error"
    SYSTEM = "system"


class EventSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


class EventCreate(BaseModel):
    """Schema for creating an event."""
    event_type: EventType
    severity: EventSeverity = EventSeverity.INFO
    title: str
    description: str = ""
    metadata: dict = Field(default_factory=dict)
    user_id: Optional[str] = None


class EventInDB(BaseModel):
    """Event stored in MongoDB."""
    id: Optional[str] = Field(None, alias="_id")
    event_type: EventType
    severity: EventSeverity
    title: str
    description: str = ""
    metadata: dict = Field(default_factory=dict)
    user_id: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)

    class Config:
        populate_by_name = True


class EventResponse(BaseModel):
    """Public event response."""
    id: str
    event_type: EventType
    severity: EventSeverity
    title: str
    description: str
    metadata: dict
    user_id: Optional[str]
    created_at: datetime
