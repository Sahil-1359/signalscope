"""
Reasoning Agent — applies logical reasoning to produce conclusions.

Responsibilities:
- Evaluate evidence strength
- Apply logical reasoning chains
- Draw conclusions with explicit reasoning traces
"""

import structlog

from app.agents.base import BaseAgent, AgentInput
from app.schemas.agent_schemas import ReasoningOutput

logger = structlog.get_logger(__name__)

REASONING_SYSTEM_PROMPT = """You are a critical research analyst. Reason over the provided evidence, then return 
ONLY a JSON object with these exact keys:
  - claims: array of minimum 3 specific factual claims (each a complete sentence referencing actual data in the evidence)
  - logical_chain: a 3-5 sentence paragraph connecting the claims to a conclusion
  - gaps: array of minimum 2 specific gaps (name the missing data type or missing experiment)

Rules:
- Do NOT use phrases like "further analysis needed" or "more research required" as standalone sentences.
- Do NOT invent numbers, authors, or results not present in the evidence.
- Every claim must be traceable to a specific chunk of evidence provided.
- If PREVIOUS RESEARCH CONTEXT is provided, use it to inform your reasoning about follow-up questions."""


class ReasoningAgent(BaseAgent):
    """Applies logical reasoning to draw evidence-based conclusions."""

    def __init__(self):
        super().__init__(
            name="reasoning_agent",
            description="Applies logical reasoning to synthesized knowledge to draw conclusions.",
        )

    async def _run(self, agent_input: AgentInput) -> dict:
        """Apply reasoning to analysis and knowledge synthesis.

        Args:
            agent_input: Query and previous agent outputs.

        Returns:
            Reasoned conclusions with reasoning chain.
        """
        query = agent_input.query
        prev = agent_input.previous_outputs

        # Pull memory context and web results from metadata (passed by orchestrator)
        metadata = agent_input.metadata or {}
        memory_context: str = metadata.get("memory_context", "")
        web_results: list = metadata.get("web_results", [])

        evidence_text = "\n".join(
            [c.get("content", "") for c in agent_input.retrieved_chunks]
        )

        # ── Build user prompt ─────────────────────────────────────
        if memory_context:
            full_prompt = (
                f"{memory_context}\n\n"
                f"NEW QUESTION: {query}\n\n"
                f"Evidence chunks:\n{evidence_text}"
            )
        else:
            full_prompt = (
                f"QUERY: {query}\n\n"
                f"EVIDENCE CHUNKS:\n{evidence_text}"
            )

        # Append web context — always after document chunks, never replacing them
        if web_results:
            web_text = "\n\nWEB SEARCH CONTEXT (supplementary — use only if documents are silent on the topic):\n"
            for r in web_results:
                snippet = r.get("content", "")[:500]
                source = r.get("source", "web")
                web_text += f"\nSource: {source}\n{snippet}\n"
            full_prompt += web_text

        full_prompt += "\n\nBased on the evidence above, produce your structured reasoning output."

        # Log the full prompt for verification (truncated for readability)
        print("\n=== REASONING_AGENT PROMPT (first 800 chars) ===")
        print(full_prompt[:800])
        print("================================================\n")

        # Use Instructor-enforced structured output — no JSON retry loop needed
        result: ReasoningOutput = await self._invoke_structured(
            prompt=full_prompt,
            response_model=ReasoningOutput,
            system_prompt=REASONING_SYSTEM_PROMPT,
        )

        logger.info(
            "ReasoningAgent structured output",
            claims_count=len(result.claims),
            gaps_count=len(result.gaps),
        )
        import json
        print("\n=== REASONING_RESULT_DUMP ===")
        print(json.dumps(result.model_dump(), indent=2))
        print("===============================\n")

        chunk_ids = []
        for prev_output in prev.values():
            if isinstance(prev_output, dict):
                chunk_ids.extend(prev_output.get("source_chunk_ids", []))

        return {
            "status": "success",
            # Store as dict so downstream agents (EvalAgent) can access via .get()
            # EvalAgent also handles Pydantic objects via _get_claims() helper
            "result": {
                "claims": result.claims,
                "logical_chain": result.logical_chain,
                "gaps": result.gaps,
            },
            "reasoning": (
                f"Drew {len(result.claims)} claims from evidence. "
                f"Identified {len(result.gaps)} evidence gaps."
            ),
            "confidence": 0.5,  # Placeholder — overwritten by EvalAgent
            "source_chunk_ids": list(set(chunk_ids)),
        }

    def validate_output(self, result: dict) -> bool:
        inner = result.get("result", {})
        return "claims" in inner
