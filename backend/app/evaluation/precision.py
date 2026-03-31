"""
Retrieval Precision Scorer — measures relevance of retrieved chunks to query.
"""

import structlog

from app.embeddings.service import get_embedding_service

logger = structlog.get_logger(__name__)


class RetrievalPrecision:
    """Measures the precision of retrieved chunks relative to the query."""

    def __init__(self):
        self.embedding_service = get_embedding_service()

    async def score(
        self,
        query: str,
        retrieved_chunks: list[dict],
        relevance_threshold: float = 0.5,
    ) -> dict:
        """Score retrieval precision.

        Args:
            query: Original query.
            retrieved_chunks: List of retrieved chunk dicts.
            relevance_threshold: Min similarity to consider relevant.

        Returns:
            Precision metrics dict.
        """
        if not retrieved_chunks:
            return {"precision": 0.0, "recall_estimate": 0.0, "avg_relevance": 0.0, "relevant_count": 0}

        import math

        query_embedding = await self.embedding_service.embed_text(query)
        scores = []

        for chunk in retrieved_chunks:
            content = chunk.get("content", "")
            if not content:
                scores.append(0.0)
                continue

            chunk_embedding = await self.embedding_service.embed_text(content)

            # Cosine similarity
            dot = sum(a * b for a, b in zip(query_embedding, chunk_embedding))
            mag_q = math.sqrt(sum(a * a for a in query_embedding))
            mag_c = math.sqrt(sum(b * b for b in chunk_embedding))
            sim = dot / (mag_q * mag_c) if mag_q and mag_c else 0.0
            scores.append(sim)

        relevant = [s for s in scores if s >= relevance_threshold]
        precision = len(relevant) / len(scores) if scores else 0.0
        avg_relevance = sum(scores) / len(scores) if scores else 0.0

        return {
            "precision": round(precision, 4),
            "recall_estimate": round(min(1.0, len(relevant) / 5), 4),
            "avg_relevance": round(avg_relevance, 4),
            "relevant_count": len(relevant),
            "total_retrieved": len(scores),
            "scores": [round(s, 4) for s in scores],
        }
