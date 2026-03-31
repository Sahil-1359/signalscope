"""
Tree Builder — builds a hierarchical retrieval tree from document chunks.

Structure: chunk (leaf) → section → document_summary → root_summary

Each level is a summarization of its children, enabling
top-down traversal for efficient retrieval.
"""

from datetime import datetime
from typing import Optional

import structlog

from app.config import get_settings
from app.database import get_collection, COLLECTIONS

logger = structlog.get_logger(__name__)


class TreeBuilder:
    """Builds hierarchical summarization trees for documents."""

    def __init__(self, llm_client=None):
        """Initialize tree builder.

        Args:
            llm_client: Optional LLM client for summarization.
                       If None, uses OpenAI via langchain.
        """
        self.settings = get_settings()
        self._llm = llm_client

    def _get_llm(self):
        """Lazy-load LLM for summarization."""
        if self._llm is None:
            from langchain_ollama import ChatOllama
            self._llm = ChatOllama(
                model=self.settings.ollama_model,
                base_url=self.settings.ollama_base_url,
                temperature=self.settings.ollama_temperature,
                # num_predict equivalent to max_tokens for Ollama
                num_predict=self.settings.ollama_max_tokens,
            )
        return self._llm

    async def build_tree(self, document_id: str) -> str:
        """Build a hierarchical tree for a document.

        Reads chunks from MongoDB, groups into sections,
        summarizes at each level, and stores tree nodes.

        Args:
            document_id: ID of the document to build tree for.

        Returns:
            ID of the root tree node.
        """
        from bson import ObjectId

        chunks_collection = get_collection(COLLECTIONS["chunks"])
        tree_nodes = get_collection(COLLECTIONS["tree_nodes"])

        # Fetch all chunks for this document
        cursor = chunks_collection.find(
            {"document_id": document_id}
        ).sort("chunk_index", 1)

        chunks = []
        async for chunk in cursor:
            chunk["_id"] = str(chunk["_id"])
            chunks.append(chunk)

        if not chunks:
            logger.warning("No chunks found for document", document_id=document_id)
            return ""

        now = datetime.utcnow()

        # ─── Level 1: Chunk nodes (leaves) ────────────────────────
        chunk_node_ids = []
        for chunk in chunks:
            node_doc = {
                "document_id": document_id,
                "parent_id": None,
                "level": "chunk",
                "content": chunk["content"],
                "summary": chunk["content"][:200] + "..." if len(chunk["content"]) > 200 else chunk["content"],
                "children_ids": [],
                "chunk_ids": [chunk["_id"]],
                "embedding_id": chunk.get("embedding_id"),
                "metadata": {"chunk_index": chunk["chunk_index"]},
                "created_at": now,
            }
            result = await tree_nodes.insert_one(node_doc)
            chunk_node_ids.append(str(result.inserted_id))

        # ─── Level 2: Section nodes ───────────────────────────────
        # Group chunks into sections (groups of ~5 chunks)
        section_size = 5
        section_node_ids = []

        for i in range(0, len(chunk_node_ids), section_size):
            group_chunk_ids = chunk_node_ids[i:i + section_size]
            group_chunks = chunks[i:i + section_size]

            # Combine content for summarization
            combined_text = "\n\n".join([c["content"] for c in group_chunks])
            section_summary = await self._summarize(
                combined_text,
                level="section",
                context=f"Section {i // section_size + 1}",
            )

            node_doc = {
                "document_id": document_id,
                "parent_id": None,
                "level": "section",
                "content": combined_text[:2000],
                "summary": section_summary,
                "children_ids": group_chunk_ids,
                "chunk_ids": [chunks[j]["_id"] for j in range(i, min(i + section_size, len(chunks)))],
                "embedding_id": None,
                "metadata": {"section_index": i // section_size},
                "created_at": now,
            }
            result = await tree_nodes.insert_one(node_doc)
            section_id = str(result.inserted_id)
            section_node_ids.append(section_id)

            # Update children to point to parent
            for child_id in group_chunk_ids:
                await tree_nodes.update_one(
                    {"_id": ObjectId(child_id)},
                    {"$set": {"parent_id": section_id}},
                )

        # ─── Level 3: Document summary ────────────────────────────
        # Combine all section summaries
        section_summaries = []
        for sid in section_node_ids:
            section_doc = await tree_nodes.find_one({"_id": ObjectId(sid)})
            if section_doc:
                section_summaries.append(section_doc["summary"])

        doc_summary = await self._summarize(
            "\n\n".join(section_summaries),
            level="document_summary",
            context="Full document",
        )

        all_chunk_ids = [c["_id"] for c in chunks]
        doc_node = {
            "document_id": document_id,
            "parent_id": None,
            "level": "document_summary",
            "content": doc_summary,
            "summary": doc_summary,
            "children_ids": section_node_ids,
            "chunk_ids": all_chunk_ids,
            "embedding_id": None,
            "metadata": {"total_chunks": len(chunks), "total_sections": len(section_node_ids)},
            "created_at": now,
        }
        result = await tree_nodes.insert_one(doc_node)
        root_id = str(result.inserted_id)

        # Update sections to point to document summary
        for section_id in section_node_ids:
            await tree_nodes.update_one(
                {"_id": ObjectId(section_id)},
                {"$set": {"parent_id": root_id}},
            )

        logger.info(
            "Tree built for document",
            document_id=document_id,
            chunk_nodes=len(chunk_node_ids),
            section_nodes=len(section_node_ids),
            root_id=root_id,
        )

        return root_id

    async def _summarize(self, text: str, level: str, context: str = "") -> str:
        """Summarize text using fast extractive summarization.

        Avoids calling the local LLM during ingestion so that large
        documents process in seconds rather than minutes.

        Args:
            text: Text to summarize.
            level: Tree level (section/document_summary).
            context: Additional context for the summary.

        Returns:
            Summary string (first 3 meaningful sentences).
        """
        clean = text.replace("\n", " ").strip()
        sentences = [s.strip() for s in clean.split(". ") if len(s.strip()) > 20]
        summary = ". ".join(sentences[:3])
        if summary and not summary.endswith("."):
            summary += "."
        return summary or clean[:300]
