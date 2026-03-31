"""
SignalScope Configuration Module.

Centralized configuration using pydantic-settings.
All settings are loaded from environment variables with sensible defaults.
"""

from functools import lru_cache
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ─── Application ──────────────────────────────────────────────
    app_name: str = "SignalScope"
    app_version: str = "0.1.0"
    debug: bool = False
    log_level: str = "INFO"

    # ─── Server ───────────────────────────────────────────────────
    host: str = "0.0.0.0"
    port: int = 8000

    # ─── MongoDB ──────────────────────────────────────────────────
    mongodb_uri: str = "mongodb://localhost:27017"
    mongodb_db_name: str = "signalscope"

    # ─── Redis ────────────────────────────────────────────────────
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"

    # ─── JWT Authentication ───────────────────────────────────────
    jwt_secret_key: str = "change-me-in-production-use-a-real-secret"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 60

    # ─── Ollama (Local LLM — no API keys needed) ──────────────────
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2"
    ollama_embedding_model: str = "nomic-embed-text"
    ollama_max_tokens: int = 4096
    ollama_temperature: float = 0.1

    # ─── ChromaDB ─────────────────────────────────────────────────
    chroma_persist_directory: str = "./data/chromadb"
    chroma_collection_name: str = "signalscope_docs"

    # ─── File Storage ─────────────────────────────────────────────
    upload_directory: str = "./data/uploads"
    max_upload_size_mb: int = 50

    # ─── Chunking ─────────────────────────────────────────────────
    chunk_size: int = 1200
    chunk_overlap: int = 200

    # ─── Retrieval ────────────────────────────────────────────────
    retrieval_top_k: int = 10
    tree_max_depth: int = 3

    # ─── Web Search (Tavily) ───────────────────────────────────────
    tavily_api_key: str = ""   # Get a free key at tavily.com (1000 searches/month)

    # ─── Langfuse Observability ───────────────────────────────────
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"

    # ─── CORS ─────────────────────────────────────────────────────
    cors_origins: list[str] = ["http://localhost:3000", "http://localhost:8000"]


@lru_cache()
def get_settings() -> Settings:
    """Get cached application settings singleton."""
    return Settings()
