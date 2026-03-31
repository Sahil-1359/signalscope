"""
Audit Logger — records every significant action for compliance and traceability.

Usage:
    from app.audit.logger import audit_log
    await audit_log(action=AuditAction.QUERY, user_id="...", details="...")
"""

import hashlib
from datetime import datetime
from typing import Optional

import structlog

from app.database import get_collection, COLLECTIONS
from app.models.audit_log import AuditAction

logger = structlog.get_logger(__name__)


async def audit_log(
    action: AuditAction,
    user_id: Optional[str] = None,
    resource_type: str = "",
    resource_id: str = "",
    details: str = "",
    request_data: Optional[str] = None,
    response_data: Optional[str] = None,
    ip_address: str = "",
    metadata: Optional[dict] = None,
) -> str:
    """Write an audit log entry to MongoDB.

    Args:
        action: The type of action being logged.
        user_id: ID of the user performing the action.
        resource_type: Type of resource affected (e.g., "document", "report").
        resource_id: ID of the affected resource.
        details: Human-readable description of the action.
        request_data: Raw request data to hash for integrity.
        response_data: Raw response data to hash for integrity.
        ip_address: Client IP address.
        metadata: Additional metadata dict.

    Returns:
        ID of the created audit log entry.
    """
    audit_collection = get_collection(COLLECTIONS["audit_logs"])

    # Hash request and response for integrity verification
    request_hash = ""
    if request_data:
        request_hash = hashlib.sha256(request_data.encode("utf-8")).hexdigest()

    response_hash = ""
    if response_data:
        response_hash = hashlib.sha256(response_data.encode("utf-8")).hexdigest()

    doc = {
        "action": action.value,
        "user_id": user_id,
        "resource_type": resource_type,
        "resource_id": resource_id,
        "details": details,
        "request_hash": request_hash,
        "response_hash": response_hash,
        "ip_address": ip_address,
        "metadata": metadata or {},
        "created_at": datetime.utcnow(),
    }

    result = await audit_collection.insert_one(doc)
    log_id = str(result.inserted_id)

    logger.info(
        "Audit log created",
        action=action.value,
        user_id=user_id,
        resource_type=resource_type,
        resource_id=resource_id,
        log_id=log_id,
    )

    return log_id
