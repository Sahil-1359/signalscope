"""
Ingestion API routes — file upload, URL ingestion, RSS feed ingestion.
"""

import hashlib
import os
from datetime import datetime

import httpx
import structlog
from bs4 import BeautifulSoup
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from pydantic import BaseModel, Field

from app.audit.logger import audit_log
from app.auth.dependencies import get_current_user
from app.config import get_settings
from app.database import get_collection, COLLECTIONS
from app.ingestion.chunker import TextChunker
from app.ingestion.parser import DocumentParser
from app.ingestion.rss import RSSReader
from app.models.audit_log import AuditAction
from app.models.event import EventType, EventSeverity

logger = structlog.get_logger(__name__)
router = APIRouter(prefix="/api/ingest", tags=["ingestion"])


class URLIngestRequest(BaseModel):
    """Request to ingest a URL."""
    url: str
    title: str = ""
    tags: list[str] = Field(default_factory=list)


class RSSIngestRequest(BaseModel):
    """Request to ingest an RSS feed."""
    feed_url: str
    name: str = ""
    tags: list[str] = Field(default_factory=list)


class IngestResponse(BaseModel):
    """Response after ingestion."""
    document_id: str
    source_id: str
    title: str
    chunk_count: int
    status: str


# ─── Helper Functions ─────────────────────────────────────────────

async def _create_source(name: str, source_type: str, uri: str, user_id: str, tags: list[str] = None) -> str:
    """Create or get existing source, returns source_id."""
    sources = get_collection(COLLECTIONS["sources"])

    existing = await sources.find_one({"uri": uri, "source_type": source_type})
    if existing:
        return str(existing["_id"])

    now = datetime.utcnow()
    doc = {
        "name": name,
        "source_type": source_type,
        "uri": uri,
        "description": "",
        "tags": tags or [],
        "status": "active",
        "document_count": 0,
        "last_fetched_at": now,
        "created_by": user_id,
        "created_at": now,
        "updated_at": now,
    }
    result = await sources.insert_one(doc)
    return str(result.inserted_id)


async def _store_document(
    source_id: str,
    title: str,
    content: str,
    url: str = None,
    file_path: str = None,
    metadata: dict = None,
) -> str:
    """Store document in MongoDB, returns document_id."""
    documents = get_collection(COLLECTIONS["documents"])

    content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()

    # Check for duplicate content
    existing = await documents.find_one({"content_hash": content_hash})
    if existing:
        logger.info("Duplicate document detected", content_hash=content_hash[:16])
        return str(existing["_id"])

    now = datetime.utcnow()
    doc = {
        "source_id": source_id,
        "title": title,
        "content": content,
        "url": url,
        "file_path": file_path,
        "content_hash": content_hash,
        "status": "processing",
        "chunk_count": 0,
        "word_count": len(content.split()),
        "metadata": metadata or {},
        "created_at": now,
        "updated_at": now,
    }
    result = await documents.insert_one(doc)
    return str(result.inserted_id)


async def _chunk_and_store(document_id: str, source_id: str, content: str) -> int:
    """Chunk text and store chunks in MongoDB. Returns chunk count."""
    chunker = TextChunker()
    chunks_data = chunker.chunk(content)

    if not chunks_data:
        return 0

    chunks_collection = get_collection(COLLECTIONS["chunks"])
    now = datetime.utcnow()

    chunk_docs = []
    for chunk in chunks_data:
        chunk_docs.append({
            "document_id": document_id,
            "source_id": source_id,
            "content": chunk["content"],
            "chunk_index": chunk["chunk_index"],
            "start_char": chunk["start_char"],
            "end_char": chunk["end_char"],
            "token_count": chunk["token_count"],
            "embedding_id": None,
            "metadata": chunk.get("metadata", {}),
            "created_at": now,
        })

    if chunk_docs:
        await chunks_collection.insert_many(chunk_docs)

        # GENERATE EMBEDDINGS AND STORE TO CHROMA DB SYNCHRONOUSLY
        try:
            from app.embeddings.service import get_embedding_service
            from app.embeddings.vector_store import get_vector_store
            from app.retrieval.tree_builder import TreeBuilder

            embedding_service = get_embedding_service()
            vector_store = get_vector_store()

            # Process in mini-batches of 10 to avoid Ollama timeouts
            BATCH_SIZE = 10
            all_ids = []
            all_embeddings = []
            all_texts = []
            all_metadatas = []

            for i in range(0, len(chunk_docs), BATCH_SIZE):
                batch = chunk_docs[i:i + BATCH_SIZE]
                batch_texts = [doc["content"] for doc in batch]
                batch_ids = [str(doc["_id"]) for doc in batch]
                batch_metas = [
                    {"document_id": document_id, "source_id": source_id, "chunk_index": doc["chunk_index"]}
                    for doc in batch
                ]

                batch_embeddings = await embedding_service.embed_batch(batch_texts)

                all_ids.extend(batch_ids)
                all_embeddings.extend(batch_embeddings)
                all_texts.extend(batch_texts)
                all_metadatas.extend(batch_metas)

                logger.info("Embedding batch done", batch=i // BATCH_SIZE + 1, total=len(chunk_docs))

            await vector_store.add_documents(
                ids=all_ids,
                embeddings=all_embeddings,
                documents=all_texts,
                metadatas=all_metadatas,
            )

            # BUILD TREE (uses fast extractive summaries — no LLM calls)
            tree_builder = TreeBuilder()
            await tree_builder.build_tree(document_id)

            logger.info("Synchronous processing complete", document_id=document_id, vectors=len(all_ids))
        except Exception as e:
            logger.error("Failed synchronous post-processing", document_id=document_id, error=str(e))


    # Update document chunk count
    documents = get_collection(COLLECTIONS["documents"])
    await documents.update_one(
        {"_id": __import__("bson").ObjectId(document_id)},
        {"$set": {"chunk_count": len(chunk_docs), "status": "processed", "updated_at": now}},
    )

    # Update source document count
    sources = get_collection(COLLECTIONS["sources"])
    await sources.update_one(
        {"_id": __import__("bson").ObjectId(source_id)},
        {"$inc": {"document_count": 1}, "$set": {"updated_at": now}},
    )

    return len(chunk_docs)


async def _log_event(event_type: EventType, title: str, description: str = "", metadata: dict = None, user_id: str = None):
    """Log a system event."""
    events = get_collection(COLLECTIONS["events"])
    await events.insert_one({
        "event_type": event_type.value,
        "severity": EventSeverity.INFO.value,
        "title": title,
        "description": description,
        "metadata": metadata or {},
        "user_id": user_id,
        "created_at": datetime.utcnow(),
    })


# ─── Routes ───────────────────────────────────────────────────────

@router.post("/upload", response_model=IngestResponse)
async def ingest_file(
    file: UploadFile = File(...),
    user: dict = Depends(get_current_user),
):
    """Ingest a file upload (PDF, DOCX, TXT, CSV).

    Parses the document, chunks it, and stores in MongoDB.

    Args:
        file: Uploaded file.
        user: Authenticated user.

    Returns:
        Ingestion result with document ID and chunk count.
    """
    settings = get_settings()
    user_id = str(user["_id"])

    # Validate file size
    content_bytes = await file.read()
    if len(content_bytes) > settings.max_upload_size_mb * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum size of {settings.max_upload_size_mb}MB",
        )

    # Save file to disk
    file_path = os.path.join(settings.upload_directory, file.filename)
    os.makedirs(os.path.dirname(file_path), exist_ok=True)
    with open(file_path, "wb") as f:
        f.write(content_bytes)

    # Parse document
    try:
        text = DocumentParser.parse(file.filename, content_bytes)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    if not text.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No text content extracted from file",
        )

    # Create source and document
    source_id = await _create_source(
        name=file.filename, source_type="file", uri=file_path, user_id=user_id,
    )
    document_id = await _store_document(
        source_id=source_id,
        title=file.filename,
        content=text,
        file_path=file_path,
    )

    # Chunk and store
    chunk_count = await _chunk_and_store(document_id, source_id, text)

    # Audit + Event logging
    await audit_log(
        action=AuditAction.INGEST_FILE,
        user_id=user_id,
        resource_type="document",
        resource_id=document_id,
        details=f"Ingested file: {file.filename} ({chunk_count} chunks)",
    )
    await _log_event(
        EventType.DOCUMENT_INGESTED,
        f"File ingested: {file.filename}",
        f"{chunk_count} chunks created",
        {"document_id": document_id, "source_id": source_id},
        user_id,
    )

    logger.info("File ingested", filename=file.filename, document_id=document_id, chunks=chunk_count)

    return IngestResponse(
        document_id=document_id,
        source_id=source_id,
        title=file.filename,
        chunk_count=chunk_count,
        status="processed",
    )


@router.post("/url", response_model=IngestResponse)
async def ingest_url(
    request: URLIngestRequest,
    user: dict = Depends(get_current_user),
):
    """Ingest content from a URL.

    Fetches the page, extracts text, chunks, and stores.

    Args:
        request: URL and optional metadata.
        user: Authenticated user.

    Returns:
        Ingestion result.
    """
    user_id = str(user["_id"])

    # Fetch URL content
    try:
        async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
            response = await client.get(request.url)
            response.raise_for_status()
            html = response.text
    except httpx.HTTPError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to fetch URL: {e}",
        )

    # Extract text from HTML
    soup = BeautifulSoup(html, "html.parser")
    # Remove script and style tags
    for tag in soup(["script", "style", "nav", "footer", "header"]):
        tag.decompose()
    text = soup.get_text(separator="\n", strip=True)

    if not text.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No text content extracted from URL",
        )

    title = request.title or soup.title.string if soup.title else request.url

    # Create source and document
    source_id = await _create_source(
        name=title, source_type="url", uri=request.url,
        user_id=user_id, tags=request.tags,
    )
    document_id = await _store_document(
        source_id=source_id, title=title, content=text, url=request.url,
    )

    chunk_count = await _chunk_and_store(document_id, source_id, text)

    await audit_log(
        action=AuditAction.INGEST_URL,
        user_id=user_id,
        resource_type="document",
        resource_id=document_id,
        details=f"Ingested URL: {request.url} ({chunk_count} chunks)",
    )
    await _log_event(
        EventType.DOCUMENT_INGESTED,
        f"URL ingested: {title}",
        f"{chunk_count} chunks created from {request.url}",
        {"document_id": document_id, "url": request.url},
        user_id,
    )

    return IngestResponse(
        document_id=document_id,
        source_id=source_id,
        title=title,
        chunk_count=chunk_count,
        status="processed",
    )


@router.post("/rss", response_model=list[IngestResponse])
async def ingest_rss(
    request: RSSIngestRequest,
    user: dict = Depends(get_current_user),
):
    """Ingest all entries from an RSS feed.

    Args:
        request: RSS feed URL and metadata.
        user: Authenticated user.

    Returns:
        List of ingestion results, one per entry.
    """
    user_id = str(user["_id"])

    # Fetch and parse RSS feed
    try:
        entries = await RSSReader.fetch_feed(request.feed_url)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    if not entries:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No entries found in RSS feed",
        )

    source_name = request.name or request.feed_url
    source_id = await _create_source(
        name=source_name, source_type="rss", uri=request.feed_url,
        user_id=user_id, tags=request.tags,
    )

    results = []
    for entry in entries:
        if not entry.content.strip():
            continue

        document_id = await _store_document(
            source_id=source_id,
            title=entry.title,
            content=entry.content,
            url=entry.url,
            metadata=entry.to_dict(),
        )

        chunk_count = await _chunk_and_store(document_id, source_id, entry.content)

        results.append(IngestResponse(
            document_id=document_id,
            source_id=source_id,
            title=entry.title,
            chunk_count=chunk_count,
            status="processed",
        ))

    await audit_log(
        action=AuditAction.INGEST_RSS,
        user_id=user_id,
        resource_type="source",
        resource_id=source_id,
        details=f"Ingested RSS: {request.feed_url} ({len(results)} entries)",
    )
    await _log_event(
        EventType.DOCUMENT_INGESTED,
        f"RSS feed ingested: {source_name}",
        f"{len(results)} entries processed",
        {"source_id": source_id, "feed_url": request.feed_url},
        user_id,
    )

    return results


@router.get("/documents")
async def list_documents(user: dict = Depends(get_current_user)):
    """Get list of ingested documents."""
    documents = get_collection(COLLECTIONS["documents"])
    cursor = documents.find().sort("created_at", -1)
    
    results = []
    async for d in cursor:
        d["id"] = str(d["_id"])
        d.pop("_id")
        results.append(d)
        
    return results


@router.delete("/documents/{document_id}")
async def delete_document(document_id: str, user: dict = Depends(get_current_user)):
    """Delete a document, its chunks, and vector embeddings."""
    from bson import ObjectId
    
    try:
        obj_id = ObjectId(document_id)
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid ID format")

    docs_col = get_collection(COLLECTIONS["documents"])
    chunks_col = get_collection(COLLECTIONS["chunks"])
    
    doc = await docs_col.find_one({"_id": obj_id})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    # Collect vector IDs
    chunk_ids = []
    cursor = chunks_col.find({"document_id": document_id})
    async for c in cursor:
        if c.get("embedding_id"):
            chunk_ids.append(c["embedding_id"])

    # Remove vectors
    if chunk_ids:
        try:
            from app.embeddings.vector_store import get_vector_store
            vector_store = get_vector_store()
            vector_store.delete(chunk_ids)
        except Exception as e:
            logger.warning("Failed to delete vectors from Chroma", error=str(e))

    # Remove MongoDB Records
    await chunks_col.delete_many({"document_id": document_id})
    await docs_col.delete_one({"_id": obj_id})
    
    return {"status": "success", "message": "Document and references deleted"}
