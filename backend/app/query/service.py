"""
Query Service — processes user queries through the full agent pipeline.
"""

import hashlib
from datetime import datetime
from typing import Optional

import structlog

from app.agents.orchestrator import AgentOrchestrator
from app.audit.logger import audit_log
from app.context.builder import get_context_builder
from app.database import get_collection, COLLECTIONS
from app.memory.session_store import get_session
from app.memory.session_memory import MemoryTurn
from app.models.audit_log import AuditAction

logger = structlog.get_logger(__name__)


class QueryService:
    """Handles query processing through the agent pipeline."""

    def __init__(self):
        self.orchestrator = AgentOrchestrator()
        self.context_builder = get_context_builder()

    async def build_context(
        self,
        query: str,
        document_id: Optional[str] = None,
    ) -> tuple[dict, list, list]:
        """Build retrieval context for a query (shared by both blocking and streaming paths).

        Returns:
            (context dict, retrieved_chunks list, tree_summaries list)
        """
        context = await self.context_builder.build_context(
            query=query,
            document_id=document_id,
        )

        vector_chunks_original = context.get("retrieved_chunks", [])

        from rank_bm25 import BM25Okapi
        from app.database import get_collection, COLLECTIONS

        chunks_col = get_collection(COLLECTIONS["chunks"])
        all_chunks = []
        cursor = chunks_col.find({"document_id": document_id}) if document_id else chunks_col.find({})
        async for c in cursor:
            all_chunks.append({
                "chunk_id": str(c.get("embedding_id", c["_id"])),
                "content": c.get("content", ""),
                "score": 0.0,
                "metadata": {"document_id": c.get("document_id", "")}
            })

        tokenized_corpus = [c["content"].lower().split() for c in all_chunks]

        if tokenized_corpus:
            bm25 = BM25Okapi(tokenized_corpus)
            bm25_scores = bm25.get_scores(query.lower().split())
            bm25_ranked = sorted(
                [{"chunk": all_chunks[i], "score": bm25_scores[i]} for i in range(len(all_chunks))],
                key=lambda x: x["score"], reverse=True
            )
            bm25_rank_map = {item["chunk"]["chunk_id"]: idx + 1 for idx, item in enumerate(bm25_ranked)}
            vector_rank_map = {chunk["chunk_id"]: idx + 1 for idx, chunk in enumerate(vector_chunks_original)}
            total_chunks = len(all_chunks)

            rrf_chunks = []
            for chunk in all_chunks:
                cid = chunk["chunk_id"]
                v_rank = vector_rank_map.get(cid, total_chunks)
                b_rank = bm25_rank_map.get(cid, total_chunks)
                rrf_score = (1.0 / (60 + b_rank)) + (1.0 / (60 + v_rank))
                chunk["score"] = rrf_score
                rrf_chunks.append(chunk)

            rrf_chunks.sort(key=lambda x: x["score"], reverse=True)
            top_12_chunks = rrf_chunks[:12]
        else:
            top_12_chunks = vector_chunks_original

        def get_overlap_ratio(text_a, text_b):
            set_a = set(text_a.lower().split())
            set_b = set(text_b.lower().split())
            union = len(set_a | set_b)
            return len(set_a & set_b) / union if union > 0 else 0

        threshold = 0.80
        retrieved_chunks = []
        for c in top_12_chunks:
            if not any(get_overlap_ratio(c["content"], a["content"]) > threshold for a in retrieved_chunks):
                retrieved_chunks.append(c)

        if len(retrieved_chunks) < 5:
            threshold = 0.70
            retrieved_chunks = []
            for c in top_12_chunks:
                if not any(get_overlap_ratio(c["content"], a["content"]) > threshold for a in retrieved_chunks):
                    retrieved_chunks.append(c)

        logger.info(f"Deduplication Applied: Initial: {len(top_12_chunks)}, Surviving: {len(retrieved_chunks)}")
        context["retrieved_chunks"] = retrieved_chunks
        tree_summaries = context.get("tree_summaries", [])

        return context, retrieved_chunks, tree_summaries

    async def process_query(
        self,
        query: str,
        user_id: str,
        document_id: str | None = None,
        session_id: str = "default",
        use_web_search: bool = True,
        fast_mode: bool = False,
    ) -> dict:
        """Process a user query through the full pipeline.

        Steps:
        1. Build context (retrieve evidence, tree summaries, events)
        2. Run agent orchestrator
        3. Store report in MongoDB
        4. Log audit event

        Args:
            query: User's query string.
            user_id: ID of the querying user.
            document_id: Optional specific document to focus search on.

        Returns:
            Report dict with status, output, and metadata.
        """
        start_time = datetime.utcnow()
        query_hash = hashlib.sha256(query.encode("utf-8")).hexdigest()

        logger.info("Processing query", query_preview=query[:80], user_id=user_id)

        # ─── 1. Build Context ─────────────────────────────────────
        context, retrieved_chunks, tree_summaries = await self.build_context(
            query=query,
            document_id=document_id,
        )

        # ─── 1b. Memory Context ───────────────────────────────────
        memory = get_session(session_id)
        memory_context = memory.get_context_block()

        # ─── 2. Create Report Document ────────────────────────────
        reports = get_collection(COLLECTIONS["reports"])
        report_doc = {
            "query": query,
            "query_hash": query_hash,
            "status": "generating",
            "output": None,
            "eval_scores": {},
            "chunk_ids_used": [],
            "tree_nodes_used": [],
            "agent_trace": [],
            "response_hash": "",
            "created_by": user_id,
            "created_at": start_time,
            "completed_at": None,
        }
        result = await reports.insert_one(report_doc)
        report_id = str(result.inserted_id)

        # ─── 3. Run Agent Pipeline ────────────────────────────────
        try:
            # Execute orchestrator to gather final results blockingly
            final_report = None
            async for event in self.orchestrator.run_streaming(
                query=query,
                context=context,
                retrieved_chunks=retrieved_chunks,
                tree_summaries=tree_summaries,
                memory_context=memory_context,
                use_web_search=use_web_search,
                fast_mode=fast_mode,
            ):
                state = event

            # Extract results
            final_report = state.get("final_report", {})
            eval_result = state.get("eval_result", {})
            agent_trace = state.get("agent_trace", [])
            status = state.get("status", "completed")

            # Collect all chunk IDs used
            chunk_ids = set()
            for agent_output in state.get("agent_outputs", {}).values():
                if isinstance(agent_output, dict):
                    chunk_ids.update([str(cid) for cid in agent_output.get("source_chunk_ids", [])])

            evidence_chunks = []
            for chunk in retrieved_chunks:
                cid = str(chunk.get("chunk_id", ""))
                if cid in chunk_ids or len(evidence_chunks) < 5:  # Fallback: always send top 5 chunks if IDs mismatch
                    evidence_chunks.append({
                        "chunk_id": cid,
                        "content": str(chunk.get("content", ""))[:800],
                        "document_id": str(chunk.get("document_id", "")),
                        "score": chunk.get("score", 0.0)
                    })

            # Hash response for audit integrity
            import json
            response_str = json.dumps(final_report, sort_keys=True, default=str)
            response_hash = hashlib.sha256(response_str.encode("utf-8")).hexdigest()

            # ─── 4. Update Report ─────────────────────────────────
            from bson import ObjectId
            await reports.update_one(
                {"_id": ObjectId(report_id)},
                {
                    "$set": {
                        "status": status,
                        "output": final_report,
                        "eval_scores": eval_result.get("eval_scores", {}),
                        "chunk_ids_used": list(chunk_ids),
                        "agent_trace": agent_trace,
                        "response_hash": response_hash,
                        "completed_at": datetime.utcnow(),
                    }
                },
            )

            # ─── 4b. Save Memory Turn ────────────────────────────
            surviving = final_report.get("key_findings", [])
            summary = final_report.get("summary", "")

            if len(surviving) >= 2 and len(summary) > 50:
                claims = [f.get("finding", str(f)) if isinstance(f, dict) else str(f) for f in surviving[:3]]
                memory.add(MemoryTurn(
                    question=query,
                    summary=summary,
                    claims=claims,
                    gaps=final_report.get("gaps", [])
                ))
                logger.info(f"[Memory] Saved turn for session {session_id}")
            else:
                logger.info(
                    f"[Memory] Turn NOT saved — insufficient quality "
                    f"(findings={len(surviving)}, summary_len={len(summary)})"
                )

        except Exception as e:
            logger.error("Query processing failed", error=str(e))
            from bson import ObjectId
            await reports.update_one(
                {"_id": ObjectId(report_id)},
                {"$set": {"status": "failed", "completed_at": datetime.utcnow()}},
            )
            final_report = {}
            eval_result = {}
            agent_trace = []
            status = "failed"
            response_hash = ""
            chunk_ids = set()
            evidence_chunks = []

        # ─── 5. Audit Log ─────────────────────────────────────────
        await audit_log(
            action=AuditAction.QUERY,
            user_id=user_id,
            resource_type="report",
            resource_id=report_id,
            details=f"Query processed: {query[:100]}",
            request_data=query,
            response_data=response_hash,
        )

        # ─── 6. Log Event ─────────────────────────────────────────
        events = get_collection(COLLECTIONS["events"])
        await events.insert_one({
            "event_type": "query_executed",
            "severity": "info",
            "title": f"Query: {query[:80]}",
            "description": f"Status: {status}, Chunks: {len(chunk_ids)}",
            "metadata": {"report_id": report_id, "status": status},
            "user_id": user_id,
            "created_at": datetime.utcnow(),
        })

        duration_ms = (datetime.utcnow() - start_time).total_seconds() * 1000

        return {
            "report_id": report_id,
            "query": query,
            "status": status,
            "output": final_report,
            "eval_scores": eval_result.get("eval_scores", {}),
            "chunk_ids_used": list(chunk_ids),
            "evidence_chunks": evidence_chunks,
            "agent_trace": agent_trace,
            "duration_ms": round(duration_ms, 2),
        }
