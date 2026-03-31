"""
Document model — represents a parsed document from a source.
"""

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class DocumentStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    PROCESSED = "processed"
    FAILED = "failed"


class DocumentCreate(BaseModel):
    """Schema for creating a new document."""
    source_id: str
    title: str
    content: str
    url: Optional[str] = None
    file_path: Optional[str] = None
    metadata: dict = Field(default_factory=dict)


class DocumentInDB(BaseModel):
    """Document stored in MongoDB."""
    id: Optional[str] = Field(None, alias="_id")
    source_id: str
    title: str
    content: str
    url: Optional[str] = None
    file_path: Optional[str] = None
    content_hash: str = ""
    status: DocumentStatus = DocumentStatus.PENDING
    chunk_count: int = 0
    word_count: int = 0
    metadata: dict = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    class Config:
        populate_by_name = True


class DocumentResponse(BaseModel):
    """Public document response."""
    id: str
    source_id: str
    title: str
    url: Optional[str]
    status: DocumentStatus
    chunk_count: int
    word_count: int
    metadata: dict
    created_at: datetime
