"""
TreeNode model — represents a node in the hierarchical retrieval tree.

Tree structure: chunk → section → document_summary → root_summary
"""

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class TreeNodeLevel(str, Enum):
    CHUNK = "chunk"
    SECTION = "section"
    DOCUMENT_SUMMARY = "document_summary"
    ROOT_SUMMARY = "root_summary"


class TreeNodeCreate(BaseModel):
    """Schema for creating a tree node."""
    document_id: str
    parent_id: Optional[str] = None
    level: TreeNodeLevel
    content: str
    summary: str = ""
    children_ids: list[str] = Field(default_factory=list)
    chunk_ids: list[str] = Field(default_factory=list)
    metadata: dict = Field(default_factory=dict)


class TreeNodeInDB(BaseModel):
    """Tree node stored in MongoDB."""
    id: Optional[str] = Field(None, alias="_id")
    document_id: str
    parent_id: Optional[str] = None
    level: TreeNodeLevel
    content: str
    summary: str = ""
    children_ids: list[str] = Field(default_factory=list)
    chunk_ids: list[str] = Field(default_factory=list)
    embedding_id: Optional[str] = None
    metadata: dict = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=datetime.utcnow)

    class Config:
        populate_by_name = True


class TreeNodeResponse(BaseModel):
    """Public tree node response."""
    id: str
    document_id: str
    parent_id: Optional[str]
    level: TreeNodeLevel
    summary: str
    children_ids: list[str]
    chunk_ids: list[str]
    created_at: datetime
