"""
Report model — represents a generated intelligence report.
"""

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class ReportStatus(str, Enum):
    GENERATING = "generating"
    COMPLETED = "completed"
    FAILED = "failed"
    REJECTED = "rejected"  # Rejected by eval system


class ReportFinding(BaseModel):
    """A single finding within a report."""
    finding: str
    confidence: float = Field(ge=0.0, le=1.0)
    source_chunk_ids: list[str] = Field(default_factory=list)


class ReportEvidence(BaseModel):
    """Evidence supporting a finding."""
    chunk_id: str
    content: str
    source_document_id: str
    relevance_score: float = Field(ge=0.0, le=1.0)


class ReportOutput(BaseModel):
    """Structured report output — matches PRD schema exactly."""
    summary: str = ""
    key_findings: list[ReportFinding] = Field(default_factory=list)
    evidence: list[ReportEvidence] = Field(default_factory=list)
    recommended_actions: list[str] = Field(default_factory=list)
    confidence_overall: float = Field(ge=0.0, le=1.0, default=0.0)


class ReportCreate(BaseModel):
    """Schema for creating a report."""
    query: str
    query_hash: str = ""


class ReportInDB(BaseModel):
    """Report stored in MongoDB."""
    id: Optional[str] = Field(None, alias="_id")
    query: str
    query_hash: str = ""
    status: ReportStatus = ReportStatus.GENERATING
    output: Optional[ReportOutput] = None
    eval_scores: dict = Field(default_factory=dict)
    chunk_ids_used: list[str] = Field(default_factory=list)
    tree_nodes_used: list[str] = Field(default_factory=list)
    agent_trace: list[dict] = Field(default_factory=list)
    response_hash: str = ""
    created_by: str = ""
    created_at: datetime = Field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None

    class Config:
        populate_by_name = True


class ReportResponse(BaseModel):
    """Public report response."""
    id: str
    query: str
    status: ReportStatus
    output: Optional[ReportOutput]
    eval_scores: dict
    chunk_ids_used: list[str]
    created_at: datetime
    completed_at: Optional[datetime]
