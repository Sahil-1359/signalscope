"""
Source model — represents an ingestion source (RSS feed, URL, file).
"""

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class SourceType(str, Enum):
    RSS = "rss"
    URL = "url"
    FILE = "file"


class SourceStatus(str, Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    ERROR = "error"


class SourceCreate(BaseModel):
    """Schema for creating a new source."""
    name: str = Field(..., min_length=1, max_length=200)
    source_type: SourceType
    uri: str = Field(..., description="URL, RSS feed URL, or file path")
    description: Optional[str] = None
    tags: list[str] = Field(default_factory=list)


class SourceInDB(BaseModel):
    """Source document as stored in MongoDB."""
    id: Optional[str] = Field(None, alias="_id")
    name: str
    source_type: SourceType
    uri: str
    description: Optional[str] = None
    tags: list[str] = Field(default_factory=list)
    status: SourceStatus = SourceStatus.ACTIVE
    document_count: int = 0
    last_fetched_at: Optional[datetime] = None
    created_by: str = ""
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    class Config:
        populate_by_name = True


class SourceResponse(BaseModel):
    """Public source response."""
    id: str
    name: str
    source_type: SourceType
    uri: str
    description: Optional[str]
    tags: list[str]
    status: SourceStatus
    document_count: int
    last_fetched_at: Optional[datetime]
    created_at: datetime
