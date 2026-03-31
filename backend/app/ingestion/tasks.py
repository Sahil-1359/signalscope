"""
Celery tasks for async document processing.

These tasks can be used for background processing of
large documents or batch ingestion operations.
"""

import structlog

logger = structlog.get_logger(__name__)


# Note: Celery tasks are defined here but the main ingestion
# pipeline runs synchronously via the API routes for MVP.
# These tasks are ready for async processing when needed.


def process_document_task(document_id: str, source_id: str) -> dict:
    """Background task to process a document.

    This is a placeholder for Celery-based async processing.
    In MVP, processing happens synchronously in the API routes.

    Args:
        document_id: ID of the document to process.
        source_id: ID of the source the document belongs to.

    Returns:
        Processing result dict.
    """
    logger.info(
        "Processing document (sync mode)",
        document_id=document_id,
        source_id=source_id,
    )

    return {
        "document_id": document_id,
        "status": "processed",
    }
