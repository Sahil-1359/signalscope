"""
Web Search Agent — extends answers beyond uploaded documents using Tavily.

Runs AFTER KnowledgeAgent and BEFORE ReasoningAgent.
Deposits web_results into state for ReasoningAgent to consume.
"""

import structlog

from app.agents.base import BaseAgent, AgentInput
from app.tools.web_search import search_web

logger = structlog.get_logger(__name__)


class WebSearchAgent(BaseAgent):
    """Retrieves supplementary web context to fill gaps in document coverage."""

    def __init__(self):
        super().__init__(
            name="web_search_agent",
            description="Searches the web to supplement document-based evidence.",
        )

    async def _run(self, agent_input: AgentInput) -> dict:
        """Build search queries from the question and known gaps, then retrieve.

        Args:
            agent_input: Query, previous outputs (gaps from analysis/knowledge).

        Returns:
            State-compatible dict with web_results and has_web_context.
        """
        question = agent_input.query
        prev = agent_input.previous_outputs

        # Pull gaps identified by earlier agents to form targeted sub-queries
        doc_gaps: list[str] = []
        for agent_name in ("analysis_agent", "knowledge_agent"):
            agent_out = prev.get(agent_name, {}).get("result", {})
            gaps = agent_out.get("gaps", []) if isinstance(agent_out, dict) else []
            for g in gaps:
                gap_text = g if isinstance(g, str) else str(g)
                if len(gap_text) > 10:
                    doc_gaps.append(gap_text)

        # Build query list: main question + up to 2 gap queries
        queries = [question] + doc_gaps[:2]

        all_results: list[dict] = []
        for q in queries[:3]:  # cap at 3 Tavily calls per pipeline run
            results = search_web(q, max_results=3)
            all_results.extend(results)

        # Deduplicate by URL (or source label for the synthesized answer)
        seen: set[str] = set()
        unique: list[dict] = []
        for r in all_results:
            key = r.get("url") or r["source"]
            if key not in seen:
                seen.add(key)
                unique.append(r)

        web_results = unique[:8]
        print(
            f"[WebSearchAgent] Retrieved {len(web_results)} web results "
            f"for {len(queries)} quer{'y' if len(queries) == 1 else 'ies'}: "
            + " | ".join(f'"{q[:50]}"' for q in queries)
        )

        return {
            "status": "success",
            "result": {
                "web_results": web_results,
                "has_web_context": len(web_results) > 0,
                "queries_used": queries,
            },
            "reasoning": (
                f"Retrieved {len(web_results)} web results "
                f"across {len(queries)} search queries."
            ),
            "confidence": 1.0 if web_results else 0.0,
            "source_chunk_ids": [],
        }

    def validate_output(self, result: dict) -> bool:
        return "web_results" in result.get("result", {})
