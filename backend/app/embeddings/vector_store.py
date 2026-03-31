"""
Vector Store — ChromaDB operations for document embeddings.

Provides CRUD operations and semantic search over stored embeddings.
"""

from typing import Optional

import chromadb
import structlog

from app.config import get_settings

logger = structlog.get_logger(__name__)


class VectorStore:
    """ChromaDB vector store for semantic search."""

    def __init__(self):
        self.settings = get_settings()
        self._client = None
        self._collection = None

    @property
    def client(self) -> chromadb.ClientAPI:
        """Lazy-load ChromaDB persistent client."""
        if self._client is None:
            self._client = chromadb.PersistentClient(
                path=self.settings.chroma_persist_directory,
            )
            logger.info(
                "ChromaDB client initialized",
                path=self.settings.chroma_persist_directory,
            )
        return self._client

    @property
    def collection(self) -> chromadb.Collection:
        """Get or create the default document collection."""
        if self._collection is None:
            self._collection = self.client.get_or_create_collection(
                name=self.settings.chroma_collection_name,
                metadata={"hnsw:space": "cosine"},
            )
            logger.info(
                "ChromaDB collection ready",
                name=self.settings.chroma_collection_name,
                count=self._collection.count(),
            )
        return self._collection

    async def add_documents(
        self,
        ids: list[str],
        embeddings: list[list[float]],
        documents: list[str],
        metadatas: Optional[list[dict]] = None,
    ) -> None:
        """Add documents with embeddings to the vector store.

        Args:
            ids: Unique document IDs.
            embeddings: Embedding vectors.
            documents: Raw text documents.
            metadatas: Optional metadata dicts for each document.
        """
        if not ids:
            return

        self.collection.add(
            ids=ids,
            embeddings=embeddings,
            documents=documents,
            metadatas=metadatas or [{}] * len(ids),
        )

        logger.info("Documents added to vector store", count=len(ids))

    async def query(
        self,
        query_embedding: list[float],
        n_results: int = 10,
        where: Optional[dict] = None,
    ) -> dict:
        """Query the vector store for similar documents.

        Args:
            query_embedding: Query vector.
            n_results: Max number of results.
            where: Optional metadata filter.

        Returns:
            Dict with ids, documents, distances, metadatas.
        """
        kwargs = {
            "query_embeddings": [query_embedding],
            "n_results": min(n_results, self.collection.count() or 1),
        }
        if where:
            kwargs["where"] = where

        results = self.collection.query(**kwargs)

        logger.info(
            "Vector search completed",
            n_results=len(results["ids"][0]) if results["ids"] else 0,
        )

        return {
            "ids": results["ids"][0] if results["ids"] else [],
            "documents": results["documents"][0] if results["documents"] else [],
            "distances": results["distances"][0] if results["distances"] else [],
            "metadatas": results["metadatas"][0] if results["metadatas"] else [],
        }

    async def delete_documents(self, ids: list[str]) -> None:
        """Delete documents from the vector store.

        Args:
            ids: Document IDs to delete.
        """
        if not ids:
            return

        self.collection.delete(ids=ids)
        logger.info("Documents deleted from vector store", count=len(ids))

    async def get_document(self, doc_id: str) -> Optional[dict]:
        """Get a single document by ID.

        Args:
            doc_id: Document ID.

        Returns:
            Document dict or None if not found.
        """
        try:
            result = self.collection.get(ids=[doc_id])
            if result["ids"]:
                return {
                    "id": result["ids"][0],
                    "document": result["documents"][0] if result["documents"] else "",
                    "metadata": result["metadatas"][0] if result["metadatas"] else {},
                }
        except Exception:
            pass
        return None

    def count(self) -> int:
        """Get the total number of documents in the store."""
        return self.collection.count()


# ─── Singleton ────────────────────────────────────────────────────
_vector_store: Optional[VectorStore] = None


def get_vector_store() -> VectorStore:
    """Get cached vector store singleton."""
    global _vector_store
    if _vector_store is None:
        _vector_store = VectorStore()
    return _vector_store
