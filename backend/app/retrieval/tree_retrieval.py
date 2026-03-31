"""
Tree Retrieval — top-down hierarchical retrieval through the document tree.

Starting from root/document_summary nodes, traverses down
through relevant sections to collect the most relevant leaf chunks.
This provides more context-aware retrieval than flat vector search alone.
"""

from typing import Optional

import structlog
from bson import ObjectId

from app.database import get_collection, COLLECTIONS
from app.embeddings.service import get_embedding_service

logger = structlog.get_logger(__name__)


class TreeRetrieval:
    """Performs tree-based hierarchical retrieval."""

    def __init__(self):
        self.embedding_service = get_embedding_service()

    async def retrieve(
        self,
        query: str,
        document_id: Optional[str] = None,
        max_chunks: int = 10,
    ) -> list[dict]:
        """Retrieve relevant chunks using tree traversal.

        Process:
        1. Find root/document_summary nodes
        2. Score each against query
        3. Traverse down relevant branches
        4. Collect the most relevant leaf chunks

        Args:
            query: User query text.
            document_id: Optional specific document to search.
            max_chunks: Maximum chunks to return.

        Returns:
            List of relevant chunk dicts with scores.
        """
        tree_nodes = get_collection(COLLECTIONS["tree_nodes"])
        chunks_collection = get_collection(COLLECTIONS["chunks"])

        # ─── Step 1: Find root nodes ──────────────────────────────
        root_filter = {"level": "document_summary"}
        if document_id:
            root_filter["document_id"] = document_id

        roots = []
        async for node in tree_nodes.find(root_filter):
            node["_id"] = str(node["_id"])
            roots.append(node)

        if not roots:
            logger.warning("No tree nodes found", document_id=document_id)
            return []

        # ─── Step 2: Score root nodes against query ───────────────
        query_embedding = await self.embedding_service.embed_text(query)

        # Score each root by embedding similarity to query
        scored_roots = []
        for root in roots:
            root_embedding = await self.embedding_service.embed_text(root["summary"])
            score = self._cosine_similarity(query_embedding, root_embedding)
            scored_roots.append({"node": root, "score": score})

        # Sort by score, take top roots
        scored_roots.sort(key=lambda x: x["score"], reverse=True)
        top_roots = scored_roots[:3]

        # ─── Step 3: Traverse down relevant branches ─────────────
        relevant_chunk_ids = []

        for root_item in top_roots:
            root = root_item["node"]
            root_score = root_item["score"]

            # Get section children
            section_ids = root.get("children_ids", [])
            if not section_ids:
                # No sections, use chunk_ids directly
                relevant_chunk_ids.extend([
                    {"chunk_id": cid, "score": root_score, "tree_path": [root["_id"]]}
                    for cid in root.get("chunk_ids", [])
                ])
                continue

            # Score sections
            scored_sections = []
            for section_id in section_ids:
                try:
                    section = await tree_nodes.find_one({"_id": ObjectId(section_id)})
                    if section:
                        section["_id"] = str(section["_id"])
                        section_embedding = await self.embedding_service.embed_text(
                            section["summary"]
                        )
                        section_score = self._cosine_similarity(
                            query_embedding, section_embedding
                        )
                        scored_sections.append({
                            "node": section,
                            "score": section_score,
                        })
                except Exception as e:
                    logger.warning("Section scoring failed", section_id=section_id, error=str(e))

            # Sort sections by score
            scored_sections.sort(key=lambda x: x["score"], reverse=True)
            top_sections = scored_sections[:3]

            # Collect chunk IDs from top sections
            for section_item in top_sections:
                section = section_item["node"]
                section_score = section_item["score"]

                for chunk_id in section.get("chunk_ids", []):
                    relevant_chunk_ids.append({
                        "chunk_id": chunk_id,
                        "score": section_score,
                        "tree_path": [root["_id"], section["_id"]],
                    })

        # ─── Step 4: Fetch and score actual chunks ────────────────
        # Deduplicate chunk IDs
        seen = set()
        unique_chunks = []
        for item in relevant_chunk_ids:
            if item["chunk_id"] not in seen:
                seen.add(item["chunk_id"])
                unique_chunks.append(item)

        # Fetch chunk content and compute final scores
        results = []
        for item in unique_chunks[:max_chunks * 2]:  # Fetch extra for final scoring
            try:
                chunk = await chunks_collection.find_one(
                    {"_id": ObjectId(item["chunk_id"])}
                )
                if chunk:
                    chunk_embedding = await self.embedding_service.embed_text(chunk["content"])
                    chunk_score = self._cosine_similarity(query_embedding, chunk_embedding)

                    # Combine tree path score with direct chunk similarity
                    combined_score = 0.4 * item["score"] + 0.6 * chunk_score

                    results.append({
                        "chunk_id": str(chunk["_id"]),
                        "content": chunk["content"],
                        "score": round(combined_score, 4),
                        "tree_score": round(item["score"], 4),
                        "direct_score": round(chunk_score, 4),
                        "document_id": chunk.get("document_id", ""),
                        "source_id": chunk.get("source_id", ""),
                        "tree_path": item["tree_path"],
                        "metadata": chunk.get("metadata", {}),
                    })
            except Exception as e:
                logger.warning(
                    "Chunk retrieval failed",
                    chunk_id=item["chunk_id"],
                    error=str(e),
                )

        # Sort by combined score and limit
        results.sort(key=lambda x: x["score"], reverse=True)
        results = results[:max_chunks]

        logger.info(
            "Tree retrieval completed",
            query_preview=query[:50],
            results=len(results),
            roots_searched=len(top_roots),
        )

        return results

    @staticmethod
    def _cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
        """Compute cosine similarity between two vectors.

        Args:
            vec_a: First vector.
            vec_b: Second vector.

        Returns:
            Cosine similarity (0-1).
        """
        import math

        dot_product = sum(a * b for a, b in zip(vec_a, vec_b))
        magnitude_a = math.sqrt(sum(a * a for a in vec_a))
        magnitude_b = math.sqrt(sum(b * b for b in vec_b))

        if magnitude_a == 0 or magnitude_b == 0:
            return 0.0

        return dot_product / (magnitude_a * magnitude_b)


async def get_tree_summaries(document_id: str) -> list[dict]:
    """Get all tree summaries for a document, ordered by level.

    Args:
        document_id: Document ID.

    Returns:
        List of tree node summaries.
    """
    tree_nodes = get_collection(COLLECTIONS["tree_nodes"])

    level_order = {"root_summary": 0, "document_summary": 1, "section": 2, "chunk": 3}
    summaries = []

    async for node in tree_nodes.find(
        {"document_id": document_id, "level": {"$ne": "chunk"}}
    ):
        summaries.append({
            "node_id": str(node["_id"]),
            "level": node["level"],
            "summary": node["summary"],
            "children_count": len(node.get("children_ids", [])),
        })

    summaries.sort(key=lambda x: level_order.get(x["level"], 99))
    return summaries
