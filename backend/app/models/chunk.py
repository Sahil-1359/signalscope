"""
Chunk model — represents a text chunk from a document.
"""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class ChunkCreate(BaseModel):
    """Schema for creating a chunk."""
    document_id: str
    source_id: str
    content: str
    chunk_index: int
    start_char: int = 0
    end_char: int = 0
    metadata: dict = Field(default_factory=dict)


class ChunkInDB(BaseModel):
    """Chunk stored in MongoDB."""
    id: Optional[str] = Field(None, alias="_id")
    document_id: str
    source_id: str
    content: str
    chunk_index: int
    start_char: int = 0
    end_char: int = 0
    token_count: int = 0
    embedding_id: Optional[str] = None
    metadata: dict = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=datetime.utcnow)

    class Config:
        populate_by_name = True


class ChunkResponse(BaseModel):
    """Public chunk response."""
    id: str
    document_id: str
    source_id: str
    content: str
    chunk_index: int
    token_count: int
    metadata: dict
    created_at: datetime
