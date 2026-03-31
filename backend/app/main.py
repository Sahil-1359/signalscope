"""
SignalScope FastAPI Application Entry Point.

Initializes the FastAPI app with CORS, lifespan events,
structured logging, and all route registrations.
"""

import os
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import httpx
from dotenv import load_dotenv

load_dotenv()

from app.config import get_settings
from app.database import (
    connect_mongodb,
    connect_redis,
    disconnect_mongodb,
    disconnect_redis,
)

# ─── Structured Logging Setup ─────────────────────────────────────
structlog.configure(
    processors=[
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.StackInfoRenderer(),
        structlog.dev.set_exc_info,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.dev.ConsoleRenderer(),
    ],
    wrapper_class=structlog.make_filtering_bound_logger(
        structlog.get_config().get("min_level", 0)
    ),
    context_class=dict,
    logger_factory=structlog.PrintLoggerFactory(),
    cache_logger_on_first_use=True,
)

logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager — connects/disconnects databases."""
    settings = get_settings()
    logger.info(
        "Starting SignalScope",
        version=settings.app_version,
        debug=settings.debug,
    )

    # Validate Required Environment Variables
    required = ["MONGODB_URI", "OLLAMA_BASE_URL"]
    optional = ["TAVILY_API_KEY", "LANGFUSE_PUBLIC_KEY"]
    missing = [k for k in required if not os.getenv(k)]
    if missing:
        raise RuntimeError(
            f"Missing required env vars: {missing}. "
            f"Check your .env file."
        )
    for k in optional:
        if not os.getenv(k):
            logger.info(f"[Startup] Optional {k} not set — feature disabled.")

    # Ensure data directories exist
    os.makedirs(settings.upload_directory, exist_ok=True)
    os.makedirs(settings.chroma_persist_directory, exist_ok=True)

    # Connect to databases
    try:
        await connect_mongodb()
    except Exception as e:
        logger.warning("MongoDB connection failed — running without DB", error=str(e))

    try:
        await connect_redis()
    except Exception as e:
        logger.warning("Redis connection failed — running without queue", error=str(e))

    logger.info("SignalScope started successfully")
    yield

    # Shutdown
    logger.info("Shutting down SignalScope")
    await disconnect_mongodb()
    await disconnect_redis()
    logger.info("SignalScope shut down")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Autonomous Research & Monitoring Agent",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    # ─── CORS ─────────────────────────────────────────────────────
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "https://*.vercel.app",
            "http://localhost:3000",
            "http://localhost:5500",
            "http://127.0.0.1:5500",
            os.getenv("FRONTEND_URL", "")
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ─── Register Routers ─────────────────────────────────────────
    from app.auth.routes import router as auth_router
    from app.audit.routes import router as audit_router
    from app.events.routes import router as events_router
    from app.ingestion.routes import router as ingestion_router
    from app.query.routes import router as query_router
    from app.reports.routes import router as reports_router

    app.include_router(auth_router)
    app.include_router(audit_router)
    app.include_router(events_router)
    app.include_router(ingestion_router)
    app.include_router(query_router)
    app.include_router(reports_router)

    # ─── Health Check ─────────────────────────────────────────────
    
    async def check_ollama_connection() -> str:
        try:
            async with httpx.AsyncClient() as c:
                r = await c.get(
                    f"{settings.ollama_base_url}/api/tags",
                    timeout=5.0
                )
            return "ok" if r.status_code == 200 else "error"
        except:
            return "unreachable"

    async def check_mongodb_connection() -> str:
        try:
            from app.database import get_database
            db = get_database()
            await db.command("ping")
            return "ok"
        except:
            return "unreachable"

    @app.get("/health", tags=["system"])
    async def health_check():
        """System health check endpoint."""
        return {
            "status": "ok",
            "ollama": await check_ollama_connection(),
            "mongodb": await check_mongodb_connection(),
            "version": "1.0.0"
        }

    # ─── Debug Route ──────────────────────────────────────────────
    @app.get("/api/debug/vector-count", tags=["system"])
    async def debug_vector_count():
        """Get total number of vectors in ChromaDB."""
        try:
            from app.embeddings.vector_store import get_vector_store
            vector_store = get_vector_store()
            return {"vector_count": vector_store.count()}
        except Exception as e:
            return {"vector_count": 0, "error": str(e)}

    return app


# Create the app instance
app = create_app()
