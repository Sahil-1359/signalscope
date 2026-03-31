"""
Vector Retrieval — semantic search over embedded chunks.

Combines the embedding service and vector store for end-to-end
query → embed → search → return results pipeline.
"""

import structlog

from app.embeddings.service import get_embedding_service
from app.embeddings.vector_store import get_vector_store
from app.database import get_collection, COLLECTIONS

logger = structlog.get_logger(__name__)


class VectorRetrieval:
    """Performs semantic similarity search over document chunks."""

    def __init__(self):
        self.embedding_service = get_embedding_service()
        self.vector_store = get_vector_store()

    async def index_chunks(self, chunks: list[dict]) -> int:
        """Embed and index chunks in the vector store.

        Args:
            chunks: List of chunk dicts with 'content', '_id', 'document_id', 'source_id'.

        Returns:
            Number of chunks indexed.
        """
        if not chunks:
            return 0

        texts = [c["content"] for c in chunks]
        ids = [str(c["_id"]) for c in chunks]
        metadatas = [
            {
                "document_id": c.get("document_id", ""),
                "source_id": c.get("source_id", ""),
                "chunk_index": c.get("chunk_index", 0),
            }
            for c in chunks
        ]

        # Generate embeddings
        embeddings = await self.embedding_service.embed_batch(texts)

        # Store in vector DB
        await self.vector_store.add_documents(
            ids=ids,
            embeddings=embeddings,
            documents=texts,
            metadatas=metadatas,
        )

        # Update chunk records with embedding IDs
        chunks_collection = get_collection(COLLECTIONS["chunks"])
        for chunk_id in ids:
            await chunks_collection.update_one(
                {"_id": __import__("bson").ObjectId(chunk_id)},
                {"$set": {"embedding_id": chunk_id}},
            )

        logger.info("Chunks indexed in vector store", count=len(ids))
        return len(ids)

    async def search(
        self,
        query: str,
        top_k: int = 10,
        source_id: str = None,
    ) -> list[dict]:
        """Search for semantically similar chunks.

        Args:
            query: Search query text.
            top_k: Number of results to return.
            source_id: Optional filter by source.

        Returns:
            List of result dicts with id, content, score, metadata.
        """
        # Embed query
        query_embedding = await self.embedding_service.embed_text(query)

        # Build filter
        where_filter = None
        if source_id:
            where_filter = {"source_id": source_id}

        # Search vector store
        results = await self.vector_store.query(
            query_embedding=query_embedding,
            n_results=top_k,
            where=where_filter,
        )

        # Format results
        search_results = []
        for i, chunk_id in enumerate(results["ids"]):
            distance = results["distances"][i] if results["distances"] else 0
            # Convert cosine distance to similarity score (0-1)
            similarity = 1 - distance

            search_results.append({
                "chunk_id": chunk_id,
                "content": results["documents"][i] if results["documents"] else "",
                "score": round(similarity, 4),
                "metadata": results["metadatas"][i] if results["metadatas"] else {},
            })

        logger.info(
            "Vector search completed",
            query_preview=query[:50],
            results=len(search_results),
        )

        return search_results


# ─── Singleton ────────────────────────────────────────────────────
_vector_retrieval = None


def get_vector_retrieval() -> VectorRetrieval:
    """Get cached vector retrieval singleton."""
    global _vector_retrieval
    if _vector_retrieval is None:
        _vector_retrieval = VectorRetrieval()
    return _vector_retrieval
