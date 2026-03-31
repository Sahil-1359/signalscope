"""
Research Agent — gathers and retrieves relevant information for a query.

Responsibilities:
- Search vector store for relevant chunks
- Use tree retrieval for hierarchical context
- Compile retrieved evidence
"""

import structlog

from app.agents.base import BaseAgent, AgentInput
from app.retrieval.vector_retrieval import get_vector_retrieval
from app.retrieval.tree_retrieval import TreeRetrieval

logger = structlog.get_logger(__name__)


class ResearchAgent(BaseAgent):
    """Gathers relevant information from the knowledge base."""

    def __init__(self):
        super().__init__(
            name="research_agent",
            description="Retrieves and compiles relevant evidence from the knowledge base.",
        )

    async def _run(self, agent_input: AgentInput) -> dict:
        """Execute research: vector search + tree retrieval.

        Args:
            agent_input: Query and context.

        Returns:
            Dict with retrieved chunks and evidence.
        """
        query = agent_input.query

        # ─── Vector Search ────────────────────────────────────────
        vector_retrieval = get_vector_retrieval()
        vector_results = []
        try:
            vector_results = await vector_retrieval.search(query, top_k=10)
        except Exception as e:
            logger.warning("Vector search failed", error=str(e))

        # ─── Tree Retrieval ───────────────────────────────────────
        tree_retrieval = TreeRetrieval()
        tree_results = []
        try:
            tree_results = await tree_retrieval.retrieve(query, max_chunks=10)
        except Exception as e:
            logger.warning("Tree retrieval failed", error=str(e))

        # ─── Merge and Deduplicate Results ────────────────────────
        seen_ids = set()
        merged = []

        for item in vector_results:
            cid = item.get("chunk_id", "")
            if cid not in seen_ids:
                seen_ids.add(cid)
                merged.append({
                    "chunk_id": cid,
                    "content": item.get("content", ""),
                    "score": item.get("score", 0),
                    "source": "vector",
                    "metadata": item.get("metadata", {}),
                })

        for item in tree_results:
            cid = item.get("chunk_id", "")
            if cid not in seen_ids:
                seen_ids.add(cid)
                merged.append({
                    "chunk_id": cid,
                    "content": item.get("content", ""),
                    "score": item.get("score", 0),
                    "source": "tree",
                    "tree_path": item.get("tree_path", []),
                    "metadata": item.get("metadata", {}),
                })

        # Sort by score
        merged.sort(key=lambda x: x["score"], reverse=True)
        top_results = merged[:15]

        chunk_ids = [r["chunk_id"] for r in top_results]

        return {
            "status": "success",
            "result": {
                "retrieved_chunks": top_results,
                "vector_count": len(vector_results),
                "tree_count": len(tree_results),
                "total_unique": len(merged),
            },
            "reasoning": f"Retrieved {len(vector_results)} vector results and {len(tree_results)} tree results. Merged to {len(top_results)} unique chunks.",
            "confidence": min(1.0, len(top_results) / 5) if top_results else 0.1,
            "source_chunk_ids": chunk_ids,
        }

    def validate_output(self, result: dict) -> bool:
        """Validate research output has retrieved chunks."""
        inner = result.get("result", {})
        return isinstance(inner.get("retrieved_chunks"), list)
