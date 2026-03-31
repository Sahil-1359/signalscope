"""
Analysis Agent — analyzes retrieved evidence and identifies key findings.

Responsibilities:
- Examine retrieved chunks for relevance and patterns
- Identify key findings supported by evidence
- Flag contradictions or inconsistencies
"""

import structlog

from app.agents.base import BaseAgent, AgentInput
from app.schemas.agent_schemas import AnalysisOutput

logger = structlog.get_logger(__name__)

ANALYSIS_SYSTEM_PROMPT = """You are a meticulous intelligence analyst. Analyze the provided evidence and return 
ONLY a JSON object with these exact keys:
  - findings: array of minimum 3 direct, specific findings extracted from the evidence chunks
  - key_themes: array of main themes identified across the chunks

Rules:
- Every finding must be directly traceable to text in the provided evidence.
- Do NOT fabricate information not present in the evidence.
- findings must be plain strings (not dicts)."""


class AnalysisAgent(BaseAgent):
    """Analyzes evidence and produces structured findings."""

    def __init__(self):
        super().__init__(
            name="analysis_agent",
            description="Analyzes retrieved evidence to identify key findings and patterns.",
        )

    async def _run(self, agent_input: AgentInput) -> dict:
        """Analyze retrieved chunks to produce findings.

        Args:
            agent_input: Query, context, and retrieved chunks.

        Returns:
            Dict with key findings and analysis.
        """
        query = agent_input.query
        chunks = agent_input.retrieved_chunks

        if not chunks:
            return {
                "status": "success",
                "result": {"findings": [], "key_themes": [], "analysis": "No evidence available."},
                "reasoning": "No retrieved chunks to analyze.",
                "confidence": 0.1,
                "source_chunk_ids": [],
            }

        evidence_text = ""
        chunk_ids = []
        for i, chunk in enumerate(chunks[:10]):
            cid = chunk.get("chunk_id", f"chunk_{i}")
            chunk_ids.append(str(cid))
            evidence_text += f"\n[Source {cid}]:\n{chunk.get('content', '')}\n"

        prompt = f"""QUERY: {query}

EVIDENCE:
{evidence_text}

Analyze the evidence above and extract your structured findings."""

        # Instructor-enforced — no JSON retry loop
        result: AnalysisOutput = await self._invoke_structured(
            prompt=prompt,
            response_model=AnalysisOutput,
            system_prompt=ANALYSIS_SYSTEM_PROMPT,
        )

        logger.info(
            "AnalysisAgent structured output",
            findings_count=len(result.findings),
            themes_count=len(result.key_themes),
        )

        return {
            "status": "success",
            "result": {
                "findings": result.findings,
                "key_themes": result.key_themes,
            },
            "reasoning": f"Analyzed {len(chunks)} chunks, found {len(result.findings)} key findings.",
            "confidence": 0.7,
            "source_chunk_ids": chunk_ids,
        }

    def validate_output(self, result: dict) -> bool:
        """Validate analysis contains findings."""
        inner = result.get("result", {})
        return "findings" in inner
