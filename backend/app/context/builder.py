"""
Context Builder — assembles structured context for the agent pipeline.

Builds the context object containing:
- System role
- Task description
- Retrieved vector chunks
- Tree summaries
- Recent events
- Agent-specific instructions

This is the MANDATORY context engineering pipeline per PRD.
"""

from datetime import datetime
from typing import Optional

import structlog

from app.context.templates import (
    SYSTEM_ROLE,
    CONTEXT_TEMPLATE,
    AGENT_INSTRUCTIONS,
    ANTI_HALLUCINATION_RULES,
    OUTPUT_SCHEMA_DESCRIPTION,
)
from app.database import get_collection, COLLECTIONS
from app.retrieval.vector_retrieval import get_vector_retrieval
from app.retrieval.tree_retrieval import TreeRetrieval, get_tree_summaries

logger = structlog.get_logger(__name__)


class ContextBuilder:
    """Builds structured context for the agent pipeline."""

    def __init__(self):
        self.vector_retrieval = get_vector_retrieval()
        self.tree_retrieval = TreeRetrieval()

    async def build_context(
        self,
        query: str,
        agent_name: Optional[str] = None,
        document_id: Optional[str] = None,
        max_chunks: int = 10,
        max_events: int = 5,
    ) -> dict:
        """Build complete structured context for the pipeline.

        Args:
            query: User's query.
            agent_name: Optional specific agent to build context for.
            document_id: Optional specific document to focus on.
            max_chunks: Maximum chunks to retrieve.
            max_events: Maximum recent events to include.

        Returns:
            Structured context dict.
        """
        logger.info("Building context", query_preview=query[:80], agent=agent_name)

        # ─── 1. Retrieve Vector Chunks ────────────────────────────
        vector_chunks = []
        try:
            vector_chunks = await self.vector_retrieval.search(query, top_k=max_chunks)
        except Exception as e:
            logger.warning("Vector retrieval failed during context build", error=str(e))

        # ─── 2. Get Tree Summaries ────────────────────────────────
        tree_summaries = []
        try:
            tree_chunks = await self.tree_retrieval.retrieve(
                query, document_id=document_id, max_chunks=max_chunks,
            )
            # Also get document-level summaries
            if document_id:
                tree_summaries = await get_tree_summaries(document_id)
            elif vector_chunks:
                # Get summaries for top document
                doc_ids = set()
                for chunk in vector_chunks[:3]:
                    did = chunk.get("metadata", {}).get("document_id", "")
                    if did:
                        doc_ids.add(did)
                for did in list(doc_ids)[:2]:
                    summaries = await get_tree_summaries(did)
                    tree_summaries.extend(summaries)
        except Exception as e:
            logger.warning("Tree retrieval failed during context build", error=str(e))

        # ─── 3. Fetch Recent Events ──────────────────────────────
        recent_events = []
        try:
            events_collection = get_collection(COLLECTIONS["events"])
            cursor = events_collection.find().sort("created_at", -1).limit(max_events)
            async for event in cursor:
                recent_events.append({
                    "type": event.get("event_type", ""),
                    "title": event.get("title", ""),
                    "timestamp": event.get("created_at", datetime.utcnow()).isoformat(),
                })
        except Exception as e:
            logger.warning("Event fetch failed during context build", error=str(e))

        # ─── 4. Get Agent-Specific Instructions ──────────────────
        instructions = AGENT_INSTRUCTIONS.get(agent_name, "")
        if not instructions:
            instructions = (
                "Provide a thorough, evidence-based analysis. "
                "Follow all anti-hallucination rules strictly."
            )

        # ─── 5. Build Formatted Context ──────────────────────────
        vector_text = self._format_chunks(vector_chunks)
        tree_text = self._format_tree_summaries(tree_summaries)
        events_text = self._format_events(recent_events)

        formatted_context = CONTEXT_TEMPLATE.format(
            system_role=SYSTEM_ROLE,
            task=f"Answer the following query: {query}",
            vector_chunks=vector_text or "No evidence retrieved.",
            tree_summaries=tree_text or "No tree summaries available.",
            recent_events=events_text or "No recent events.",
            instructions=f"{instructions}\n\n{ANTI_HALLUCINATION_RULES}",
            output_format=OUTPUT_SCHEMA_DESCRIPTION,
        )

        context = {
            "system_role": SYSTEM_ROLE,
            "task": query,
            "retrieved_chunks": vector_chunks,
            "tree_summaries": tree_summaries,
            "recent_events": recent_events,
            "instructions": instructions,
            "anti_hallucination_rules": ANTI_HALLUCINATION_RULES,
            "output_schema": OUTPUT_SCHEMA_DESCRIPTION,
            "formatted_context": formatted_context,
        }

        logger.info(
            "Context built",
            chunks=len(vector_chunks),
            tree_summaries=len(tree_summaries),
            events=len(recent_events),
        )

        return context

    @staticmethod
    def _format_chunks(chunks: list[dict]) -> str:
        """Format chunks for prompt insertion."""
        if not chunks:
            return ""
        lines = []
        for chunk in chunks:
            cid = chunk.get("chunk_id", "unknown")
            content = chunk.get("content", "")[:500]
            score = chunk.get("score", 0)
            lines.append(f"[{cid}] (relevance: {score})\n{content}\n")
        return "\n".join(lines)

    @staticmethod
    def _format_tree_summaries(summaries: list[dict]) -> str:
        """Format tree summaries for prompt insertion."""
        if not summaries:
            return ""
        lines = []
        for s in summaries:
            level = s.get("level", "unknown")
            summary = s.get("summary", "")[:300]
            lines.append(f"[{level}]: {summary}")
        return "\n".join(lines)

    @staticmethod
    def _format_events(events: list[dict]) -> str:
        """Format recent events for prompt insertion."""
        if not events:
            return ""
        lines = []
        for e in events:
            lines.append(f"[{e.get('timestamp', '')}] {e.get('type', '')}: {e.get('title', '')}")
        return "\n".join(lines)


# ─── Singleton ────────────────────────────────────────────────────
_context_builder: Optional[ContextBuilder] = None


def get_context_builder() -> ContextBuilder:
    """Get cached context builder singleton."""
    global _context_builder
    if _context_builder is None:
        _context_builder = ContextBuilder()
    return _context_builder
