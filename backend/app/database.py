"""
SignalScope Database Module.

Manages async connections to MongoDB (via Motor) and Redis.
Provides connection lifecycle management for FastAPI lifespan events.
"""

import structlog
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from redis.asyncio import Redis

from app.config import get_settings

logger = structlog.get_logger(__name__)

# ─── Global Connection Instances ──────────────────────────────────
_mongo_client: AsyncIOMotorClient | None = None
_mongo_db: AsyncIOMotorDatabase | None = None
_redis_client: Redis | None = None


async def connect_mongodb() -> None:
    """Initialize MongoDB connection."""
    global _mongo_client, _mongo_db
    settings = get_settings()
    logger.info("Connecting to MongoDB", uri=settings.mongodb_uri)
    _mongo_client = AsyncIOMotorClient(settings.mongodb_uri)
    _mongo_db = _mongo_client[settings.mongodb_db_name]
    # Verify connection
    await _mongo_client.admin.command("ping")
    logger.info("MongoDB connected successfully", db=settings.mongodb_db_name)


async def disconnect_mongodb() -> None:
    """Close MongoDB connection."""
    global _mongo_client, _mongo_db
    if _mongo_client:
        _mongo_client.close()
        _mongo_client = None
        _mongo_db = None
        logger.info("MongoDB disconnected")


async def connect_redis() -> None:
    """Initialize Redis connection."""
    global _redis_client
    settings = get_settings()
    logger.info("Connecting to Redis", url=settings.redis_url)
    _redis_client = Redis.from_url(settings.redis_url, decode_responses=True)
    await _redis_client.ping()
    logger.info("Redis connected successfully")


async def disconnect_redis() -> None:
    """Close Redis connection."""
    global _redis_client
    if _redis_client:
        await _redis_client.close()
        _redis_client = None
        logger.info("Redis disconnected")


def get_database() -> AsyncIOMotorDatabase:
    """Get MongoDB database instance. Raises if not connected."""
    if _mongo_db is None:
        raise RuntimeError("MongoDB is not connected. Call connect_mongodb() first.")
    return _mongo_db


def get_redis() -> Redis:
    """Get Redis client instance. Raises if not connected."""
    if _redis_client is None:
        raise RuntimeError("Redis is not connected. Call connect_redis() first.")
    return _redis_client


# ─── Collection Accessors ─────────────────────────────────────────

def get_collection(name: str):
    """Get a MongoDB collection by name."""
    db = get_database()
    return db[name]


# Standard collection names
COLLECTIONS = {
    "sources": "sources",
    "documents": "documents",
    "chunks": "chunks",
    "tree_nodes": "tree_nodes",
    "events": "events",
    "reports": "reports",
    "audit_logs": "audit_logs",
    "users": "users",
}
