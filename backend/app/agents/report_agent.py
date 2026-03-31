"""
Report Agent — generates structured intelligence reports.

Responsibilities:
- Compile all agent outputs into final report
- Handle both structured and raw LLM outputs from previous agents
- Ensure output always has summary, key_findings, recommended_actions
"""

import structlog
import json

from app.agents.base import BaseAgent, AgentInput
from app.schemas.agent_schemas import ReportOutput

logger = structlog.get_logger(__name__)


class ReportAgent(BaseAgent):
    """Generates structured intelligence reports from agent pipeline outputs."""

    def __init__(self):
        super().__init__(
            name="report_agent",
            description="Compiles analysis and reasoning into structured intelligence reports.",
        )

    async def _run(self, agent_input: AgentInput) -> dict:
        """Generate a structured report.

        Args:
            agent_input: Query and all previous agent outputs.

        Returns:
            Structured report matching PRD schema.
        """
        query = agent_input.query
        prev = agent_input.previous_outputs
        chunks = agent_input.retrieved_chunks

        # Gather available data
        analysis_result = prev.get("analysis_agent", {}).get("result", {})
        knowledge_result = prev.get("knowledge_agent", {}).get("result", {})
        reasoning_result = prev.get("reasoning_agent", {}).get("result", {})

        findings_text = self._extract_text(analysis_result, "findings", "overall_assessment")
        synthesis_text = self._extract_text(knowledge_result, "synthesized_knowledge", "structured_findings")
        conclusions_text = json.dumps(reasoning_result, indent=2)

        # Build evidence from actual retrieved chunks
        evidence_text = ""
        chunk_ids = []
        for c in chunks[:8]:
            cid = c.get("chunk_id", "unknown")
            chunk_ids.append(cid)
            evidence_text += f"[{cid}]: {c.get('content', '')[:300]}\n"

        # Simple, clear prompt that llama3.2 can handle
        prompt = f"""Answer the following question using ONLY the evidence provided. Be thorough and detailed.

QUESTION: {query}

EVIDENCE FROM DOCUMENTS:
{evidence_text or "No evidence available."}

PREVIOUS ANALYSIS:
{findings_text}
{synthesis_text}
{conclusions_text}

IMPORTANT: Answer ONLY based on the provided evidence. If the evidence doesn't contain enough information, identify what is missing in the gaps field. You must strictly output JSON matching the ReportOutput schema."""

        report_obj = await self._invoke_structured(
            prompt=prompt,
            response_model=ReportOutput,
            system_prompt=(
                "You are a final intelligence compiler synthesizing all evidence securely and logically. "
                "CRITICAL RULES YOU MUST FOLLOW: "
                "1. The summary field MUST be 2-4 complete sentences minimum. "
                "It must never be empty, 'N/A', or a single phrase. "
                "2. If the question is broad (e.g. 'tell me about this'), "
                "summarise the main topic, method, and conclusion of the evidence provided. "
                "3. key_findings must contain at minimum 2 items. "
                "If evidence supports only one finding, split it into two specific sub-findings. "
                "4. reasoning must be at least 3 sentences explaining "
                "how the claims connect to the conclusion. "
                "5. Never return empty strings for any required field."
            )
        )

        print("=== REPORT AGENT RAW OUTPUT ===")
        print(report_obj.model_dump() if hasattr(report_obj, 'model_dump') else report_obj)
        print("=== END REPORT AGENT OUTPUT ===")

        result = report_obj.model_dump()

        # Add tracking fields to the results dict
        result["confidence_overall"] = 0.8
        
        # We also need to construct "evidence_cards" for UI rendering or evaluation
        # The user requested that we do not drop document chunks
        evidence_cards = []
        for c in chunks[:8]:
            evidence_cards.append({
                "chunk_id": c.get("chunk_id", "unknown"),
                "content": c.get("content", str(c)),
                "relevance_score": c.get("relevance_score", 0.8)
            })
        result["evidence_cards"] = evidence_cards

        # Normalize key_findings to always be list of dicts with finding and source_chunk_ids
        normalized_findings = []
        for f in result.get("key_findings", []):
            if isinstance(f, str):
                normalized_findings.append({
                    "finding": f,
                    "confidence": 0.8,
                    "source_chunk_ids": chunk_ids[:3],
                })
            elif isinstance(f, dict):
                if "finding" not in f:
                    if len(f.keys()) > 0:
                        first_key = list(f.keys())[0]
                        f["finding"] = str(f[first_key])
                    else:
                        f["finding"] = "Unknown finding"
                if "source_chunk_ids" not in f:
                    f["source_chunk_ids"] = chunk_ids[:3]
                normalized_findings.append(f)
        result["key_findings"] = normalized_findings

        return {
            "status": "success",
            "result": result,
            "reasoning": f"Generated report with {len(normalized_findings)} findings.",
            "confidence": 0.8,
            "source_chunk_ids": chunk_ids,
        }

    def _extract_text(self, result: dict, *keys) -> str:
        """Extract readable text from an agent result, handling raw_response."""
        if "raw_response" in result:
            return result["raw_response"][:500]

        parts = []
        for key in keys:
            val = result.get(key)
            if val:
                if isinstance(val, str):
                    parts.append(val)
                elif isinstance(val, list):
                    for item in val:
                        if isinstance(item, dict):
                            parts.append(str(item.get("finding", item.get("conclusion", str(item)))))
                        else:
                            parts.append(str(item))
        return "\n".join(parts) if parts else ""

    def validate_output(self, result: dict) -> bool:
        """Validate report has at minimum a summary."""
        inner = result.get("result", {})
        return bool(inner.get("summary"))
