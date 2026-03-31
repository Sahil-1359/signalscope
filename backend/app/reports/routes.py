"""
Report routes — retrieve stored reports.
"""

import structlog
from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.auth.dependencies import get_current_user
from app.database import get_collection, COLLECTIONS

logger = structlog.get_logger(__name__)
router = APIRouter(prefix="/api/reports", tags=["reports"])


@router.get("/{report_id}")
async def get_report(
    report_id: str,
    user: dict = Depends(get_current_user),
):
    """Get a report by ID.

    Args:
        report_id: MongoDB report ID.
        user: Authenticated user.

    Returns:
        Report document.
    """
    reports = get_collection(COLLECTIONS["reports"])

    try:
        report = await reports.find_one({"_id": ObjectId(report_id)})
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid report ID format",
        )

    if not report:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Report not found",
        )

    report["_id"] = str(report["_id"])
    report["id"] = report.pop("_id")

    return report


@router.get("")
async def list_reports(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    status_filter: str = None,
    user: dict = Depends(get_current_user),
):
    """List reports with pagination.

    Args:
        skip: Pagination offset.
        limit: Max results.
        status_filter: Optional status filter (completed, failed, rejected).
        user: Authenticated user.

    Returns:
        List of report summaries.
    """
    reports = get_collection(COLLECTIONS["reports"])

    query_filter = {}
    if status_filter:
        query_filter["status"] = status_filter

    cursor = reports.find(
        query_filter,
        # Project only summary fields for listing
        {
            "query": 1,
            "status": 1,
            "output.summary": 1,
            "output.confidence_overall": 1,
            "eval_scores": 1,
            "created_by": 1,
            "created_at": 1,
            "completed_at": 1,
        },
    ).sort("created_at", -1).skip(skip).limit(limit)

    result = []
    async for doc in cursor:
        doc["_id"] = str(doc["_id"])
        doc["id"] = doc.pop("_id")
        result.append(doc)

    return result
