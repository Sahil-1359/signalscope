"""
Report Service — generates and manages intelligence reports.
"""

import json
from datetime import datetime

import structlog
from bson import ObjectId

from app.database import get_collection, COLLECTIONS
from app.evaluation.confidence import ConfidenceScorer
from app.evaluation.hallucination import HallucinationDetector
from app.evaluation.llm_judge import LLMJudge
from app.evaluation.precision import RetrievalPrecision

logger = structlog.get_logger(__name__)


class ReportService:
    """Manages report generation and post-generation evaluation."""

    def __init__(self):
        self.llm_judge = LLMJudge()
        self.hallucination_detector = HallucinationDetector()
        self.retrieval_precision = RetrievalPrecision()

    async def evaluate_report(self, report_id: str) -> dict:
        """Run full evaluation suite on a generated report.

        Args:
            report_id: MongoDB report ID.

        Returns:
            Comprehensive evaluation results.
        """
        reports = get_collection(COLLECTIONS["reports"])
        chunks_collection = get_collection(COLLECTIONS["chunks"])

        report = await reports.find_one({"_id": ObjectId(report_id)})
        if not report:
            raise ValueError(f"Report {report_id} not found")

        output = report.get("output", {})
        query = report.get("query", "")
        chunk_ids = report.get("chunk_ids_used", [])

        # Fetch evidence texts
        evidence_texts = []
        for cid in chunk_ids[:15]:
            try:
                chunk = await chunks_collection.find_one({"_id": ObjectId(cid)})
                if chunk:
                    evidence_texts.append(chunk.get("content", ""))
            except Exception:
                pass

        # ─── 1. LLM-as-Judge ─────────────────────────────────────
        summary = output.get("summary", "")
        judge_scores = await self.llm_judge.evaluate(query, summary, evidence_texts)

        # ─── 2. Hallucination Detection ──────────────────────────
        findings = output.get("key_findings", [])
        claims = [f.get("finding", "") for f in findings if isinstance(f, dict)]
        hallucination_result = await self.hallucination_detector.detect(claims, evidence_texts)

        # ─── 3. Retrieval Precision ──────────────────────────────
        chunk_dicts = [{"content": t} for t in evidence_texts]
        precision_result = await self.retrieval_precision.score(query, chunk_dicts)

        # ─── 4. Composite Confidence ─────────────────────────────
        eval_scores = {
            "factual_accuracy": judge_scores.get("accuracy", 0.5),
            "hallucination_score": hallucination_result.get("hallucination_score", 0.5),
            "evidence_support": judge_scores.get("relevance", 0.5),
            "citation_quality": judge_scores.get("citation_quality", 0.5),
        }
        confidence_result = ConfidenceScorer.compute(
            eval_scores,
            retrieval_precision=precision_result.get("precision", 0.5),
        )

        # ─── 5. Update Report ────────────────────────────────────
        full_eval = {
            "judge_scores": judge_scores,
            "hallucination": hallucination_result,
            "retrieval_precision": precision_result,
            "confidence": confidence_result,
        }

        new_status = "completed" if confidence_result.get("accept", True) else "rejected"
        await reports.update_one(
            {"_id": ObjectId(report_id)},
            {"$set": {"eval_scores": full_eval, "status": new_status}},
        )

        logger.info(
            "Report evaluation complete",
            report_id=report_id,
            composite=confidence_result.get("composite_score"),
            accepted=confidence_result.get("accept"),
        )

        return full_eval
