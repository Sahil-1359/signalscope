"""
Embedding Service — generates vector embeddings using Ollama (local, free).

Uses nomic-embed-text via Ollama for high-quality local embeddings.
No API keys required.
"""

import httpx
import structlog
from typing import Optional

from app.config import get_settings

logger = structlog.get_logger(__name__)


class EmbeddingService:
    """Generates vector embeddings using Ollama (local)."""

    def __init__(self):
        self.settings = get_settings()
        self._model = self.settings.ollama_embedding_model
        self._base_url = self.settings.ollama_base_url

    async def embed_text(self, text: str) -> list[float]:
        """Generate embedding for a single text string via Ollama.

        Args:
            text: Text to embed.

        Returns:
            Embedding vector as list of floats.
        """
        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(
                    f"{self._base_url}/api/embed",
                    json={"model": self._model, "input": text[:8000]},
                )
                response.raise_for_status()
                data = response.json()
                embedding = data["embeddings"][0]
                logger.debug("Ollama embedding generated", dim=len(embedding))
                return embedding
        except Exception as e:
            logger.error("Ollama embedding failed", error=str(e))
            raise ValueError(f"Embedding generation failed: {e}")

    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """Generate embeddings for a batch of texts.

        Args:
            texts: List of texts to embed.

        Returns:
            List of embedding vectors.
        """
        if not texts:
            return []

        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                response = await client.post(
                    f"{self._base_url}/api/embed",
                    json={"model": self._model, "input": [t[:8000] for t in texts]},
                )
                response.raise_for_status()
                data = response.json()
                embeddings = data["embeddings"]
                logger.info("Ollama batch embeddings generated", count=len(embeddings))
                return embeddings
        except Exception as e:
            logger.error("Ollama batch embedding failed", error=str(e))
            # Fall back to one-by-one
            results = []
            for t in texts:
                try:
                    emb = await self.embed_text(t)
                    results.append(emb)
                except Exception:
                    results.append([0.0] * 768)  # Zero vector fallback
            return results


# ─── Singleton ────────────────────────────────────────────────────
_embedding_service: Optional[EmbeddingService] = None


def get_embedding_service() -> EmbeddingService:
    """Get cached embedding service singleton."""
    global _embedding_service
    if _embedding_service is None:
        _embedding_service = EmbeddingService()
    return _embedding_service
