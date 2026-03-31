"""
Query API routes — the main intelligence query endpoint.
"""

import json
from typing import Optional

import structlog
from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse, Response
from pydantic import BaseModel, Field
import re

from app.auth.dependencies import get_current_user
from app.memory.session_store import get_session, clear_session
from app.query.service import QueryService
from app.pdf.generator import build_pdf
from app.query.service import QueryService

logger = structlog.get_logger(__name__)
router = APIRouter(prefix="/api", tags=["query"])


class QueryRequest(BaseModel):
    """User query request."""
    query: str = Field(..., min_length=3, max_length=2000)
    document_id: Optional[str] = None
    session_id: str = "default"
    use_web_search: bool = True
    fast_mode: bool = False


class QueryResponse(BaseModel):
    """Query response with structured report."""
    report_id: str
    query: str
    status: str
    output: dict = Field(default_factory=dict)
    eval_scores: dict = Field(default_factory=dict)
    chunk_ids_used: list[str] = Field(default_factory=list)
    evidence_chunks: list[dict] = Field(default_factory=list)
    agent_trace: list[dict] = Field(default_factory=list)
    duration_ms: float = 0.0


@router.post("/query", response_model=QueryResponse)
async def run_query(
    request: QueryRequest,
    user: dict = Depends(get_current_user),
):
    """Execute an intelligence query (blocking — returns full report).

    Runs the full agent pipeline:
    Research → Analysis → Knowledge → WebSearch → Reasoning → Report → Eval

    Args:
        request: Query string, session options, and optional document filter.
        user: Authenticated user.

    Returns:
        Structured intelligence report with evaluation scores.
    """
    user_id = str(user["_id"])

    service = QueryService()
    result = await service.process_query(
        query=request.query,
        user_id=user_id,
        document_id=request.document_id,
        session_id=request.session_id,
        use_web_search=request.use_web_search,
        fast_mode=request.fast_mode,
    )

    return QueryResponse(**result)


@router.post("/query/stream")
async def run_query_stream(
    request: QueryRequest,
    user: dict = Depends(get_current_user),
):
    """Execute an intelligence query with Server-Sent Events streaming.

    Yields SSE events as each agent completes:
        data: {"type": "progress", "stage": "...", "message": "..."}
        data: {"type": "complete", "report": {...}, "web_sources": [...], ...}
        data: {"type": "error",   "message": "...", "failed_agent": "..."}

    Args:
        request: Query string, session options, and optional document filter.
        user: Authenticated user.
    """
    user_id = str(user["_id"])
    session_id = request.session_id

    service = QueryService()

    async def event_stream():
        try:
            # Build retrieval context (hybrid BM25/vector + deduplication)
            context, retrieved_chunks, tree_summaries = \
                await service.build_context(request.query, request.document_id)

            # Inject memory context from prior turns
            memory = get_session(session_id)
            memory_context = memory.get_context_block()
            turn_count = len(list(memory._turns))

            if memory_context:
                logger.info(
                    "Memory context injected",
                    session_id=session_id,
                    turns=turn_count,
                )

            async for event in service.orchestrator.run_streaming(
                query=request.query,
                context=context,
                retrieved_chunks=retrieved_chunks,
                tree_summaries=tree_summaries,
                memory_context=memory_context,
                use_web_search=request.use_web_search,
                fast_mode=request.fast_mode,
            ):
                # After pipeline completes, save turn to memory
                if event.get("type") == "complete":
                    report = event.get("report", {})
                    surviving = report.get("key_findings", [])
                    summary = report.get("summary", "")

                    if len(surviving) >= 2 and len(summary) > 50:
                        from app.memory.session_memory import MemoryTurn
                        claims = [
                            f.get("finding", str(f)) if isinstance(f, dict) else str(f)
                            for f in surviving[:3]
                        ]
                        memory.add(MemoryTurn(
                            question=request.query,
                            summary=summary,
                            claims=claims,
                            gaps=report.get("gaps", []),
                        ))
                        logger.info(f"[Memory] Saved turn for session {session_id}")
                    else:
                        logger.info(
                            f"[Memory] Turn NOT saved — insufficient quality "
                            f"(findings={len(surviving)}, summary_len={len(summary)})"
                        )

                yield f"data: {json.dumps(event)}\n\n"

        except Exception as e:
            logger.error("SSE stream failed", error=str(e))
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Access-Control-Allow-Origin": "*",
        },
    )


@router.post("/session/clear")
async def clear_session_memory(
    session_id: str = Query(default="default"),
    user: dict = Depends(get_current_user),
):
    """Clear all conversation memory for the given session.

    Args:
        session_id: The session identifier to clear.
        user: Authenticated user.

    Returns:
        Status confirmation.
    """
    clear_session(session_id)
    logger.info("Session memory cleared", session_id=session_id)
    return {"status": "cleared", "session_id": session_id}


class PDFRequest(BaseModel):
    report: dict
    query: str

@router.post("/report/pdf")
async def generate_report_pdf(request: PDFRequest):
    pdf_bytes = build_pdf(
        report=request.report,
        query=request.query
    )
    slug = re.sub(r'[^a-z0-9]+', '-',
                  request.query.lower())[:40]
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition":
                f'attachment; filename="signalscope-{slug}.pdf"'
        }
    )
