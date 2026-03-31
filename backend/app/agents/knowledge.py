"""
Knowledge Agent — manages and synthesizes knowledge from the knowledge base.

Responsibilities:
- Synthesize information from multiple sources
- Resolve conflicts between sources
- Build coherent knowledge representation
"""

import structlog

from app.agents.base import BaseAgent, AgentInput
from app.schemas.agent_schemas import KnowledgeOutput

logger = structlog.get_logger(__name__)


class KnowledgeAgent(BaseAgent):
    """Synthesizes knowledge from multiple evidence sources."""

    def __init__(self):
        super().__init__(
            name="knowledge_agent",
            description="Synthesizes and organizes knowledge from retrieved evidence.",
        )

    async def _run(self, agent_input: AgentInput) -> dict:
        """Synthesize knowledge from analysis findings and evidence.

        Args:
            agent_input: Query, retrieved chunks, analysis output.

        Returns:
            Synthesized knowledge structure.
        """
        query = agent_input.query
        chunks = agent_input.retrieved_chunks
        prev = agent_input.previous_outputs

        analysis = prev.get("analysis_agent", {}).get("result", {})
        findings = analysis.get("findings", [])

        # Build context from chunks and findings
        chunk_texts = "\n".join([
            f"[{c.get('chunk_id', 'unknown')}]: {c.get('content', '')[:300]}"
            for c in chunks[:10]
        ])

        findings_text = "\n".join([
            f"- {f}" if isinstance(f, str) else f"- {f.get('finding', '')} (confidence: {f.get('confidence', 0)})"
            for f in findings
        ])

        tree_summaries = "\n".join([
            f"[{s.get('level', '')}]: {s.get('summary', '')}"
            for s in agent_input.tree_summaries[:5]
        ])

        prompt = f"""You are a knowledge synthesis specialist. Organize and synthesize the following evidence and findings into a coherent knowledge structure.

QUERY: {query}

ANALYSIS FINDINGS:
{findings_text or "No prior findings available."}

TREE SUMMARIES:
{tree_summaries or "No tree summaries available."}

EVIDENCE CHUNKS:
{chunk_texts or "No evidence available."}

Produce a JSON knowledge synthesis based on the KnowledgeOutput schema provided.

Rules:
- Base synthesis strictly on provided evidence
- Identify distinct knowledge categories explicitly
- Do NOT invent connections not supported by evidence"""

        result_obj = await self._invoke_structured(
            prompt=prompt,
            response_model=KnowledgeOutput,
            system_prompt="You are an expert system that synthesizes knowledge into structured categories."
        )

        # Print model dump as requested
        print("\n\n=== KNOWLEDGE OUTPUT Pydantic ===")
        print(result_obj.model_dump())
        print("=================================\n\n")

        chunk_ids = [c.get("chunk_id", "") for c in chunks[:10]]

        # Since we don't have information_quality in our new schema, default confidence to 0.8
        return {
            "status": "success",
            "result": {
                "synthesized_knowledge": result_obj.knowledge_buckets,
                "structured_findings": result_obj.structured_findings,
            },
            "reasoning": f"Synthesized knowledge into {len(result_obj.knowledge_buckets)} buckets with {len(result_obj.structured_findings)} findings.",
            "confidence": 0.8,
            "source_chunk_ids": chunk_ids,
        }

    def validate_output(self, result: dict) -> bool:
        inner = result.get("result", {})
        return "synthesized_knowledge" in inner or "knowledge_buckets" in inner
