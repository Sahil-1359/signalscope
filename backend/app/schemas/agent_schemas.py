from pydantic import BaseModel, Field
from typing import Optional

class ReasoningOutput(BaseModel):
    claims: list[str] = Field(
        min_length=3,
        description="Minimum 3 specific factual claims grounded in the evidence"
    )
    logical_chain: str = Field(
        description="3-5 sentences connecting the claims to a conclusion"
    )
    gaps: list[str] = Field(
        min_length=2,
        description="Minimum 2 specific gaps in the evidence"
    )

class AnalysisOutput(BaseModel):
    findings: list[str] = Field(
        min_length=3,
        description="Direct findings extracted from chunks"
    )
    key_themes: list[str] = Field(
        description="Main themes identified across chunks"
    )

class KnowledgeOutput(BaseModel):
    knowledge_buckets: list[str] = Field(
        min_length=2,
        description="Distinct knowledge categories found"
    )
    structured_findings: list[str] = Field(
        min_length=2,
        description="Findings mapped to their categories"
    )

class ReportOutput(BaseModel):
    summary: str = Field(
        description="2-3 sentence summary of findings"
    )
    key_findings: list[dict] = Field(
        description="List of finding dicts with 'finding' key"
    )
    reasoning: str = Field(
        description="Logical reasoning narrative"
    )
    gaps: list[str] = Field(
        default_factory=list,
        description="Evidence gaps identified"
    )
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    recommended_actions: list[str] = Field(default_factory=list)
