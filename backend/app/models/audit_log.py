"""
AuditLog model — records every significant action for compliance.
"""

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class AuditAction(str, Enum):
    LOGIN = "login"
    REGISTER = "register"
    INGEST_FILE = "ingest_file"
    INGEST_URL = "ingest_url"
    INGEST_RSS = "ingest_rss"
    QUERY = "query"
    REPORT_GENERATED = "report_generated"
    REPORT_REJECTED = "report_rejected"
    SOURCE_CREATED = "source_created"
    SOURCE_DELETED = "source_deleted"
    SETTINGS_CHANGED = "settings_changed"
    ERROR = "error"


class AuditLogCreate(BaseModel):
    """Schema for creating an audit log entry."""
    action: AuditAction
    user_id: Optional[str] = None
    resource_type: str = ""
    resource_id: str = ""
    details: str = ""
    request_hash: str = ""
    response_hash: str = ""
    ip_address: str = ""
    metadata: dict = Field(default_factory=dict)


class AuditLogInDB(BaseModel):
    """Audit log stored in MongoDB."""
    id: Optional[str] = Field(None, alias="_id")
    action: AuditAction
    user_id: Optional[str] = None
    resource_type: str = ""
    resource_id: str = ""
    details: str = ""
    request_hash: str = ""
    response_hash: str = ""
    ip_address: str = ""
    metadata: dict = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=datetime.utcnow)

    class Config:
        populate_by_name = True


class AuditLogResponse(BaseModel):
    """Public audit log response."""
    id: str
    action: AuditAction
    user_id: Optional[str]
    resource_type: str
    resource_id: str
    details: str
    ip_address: str
    created_at: datetime
