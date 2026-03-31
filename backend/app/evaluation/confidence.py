"""
Confidence Scorer — computes composite confidence from multiple evaluation signals.
"""

import structlog

logger = structlog.get_logger(__name__)


class ConfidenceScorer:
    """Combines multiple evaluation signals into a composite confidence score."""

    # Signal weights for composite scoring
    WEIGHTS = {
        "factual_accuracy": 0.25,
        "hallucination_inverse": 0.25,
        "evidence_support": 0.20,
        "retrieval_precision": 0.15,
        "citation_quality": 0.15,
    }

    @classmethod
    def compute(
        cls,
        eval_scores: dict,
        retrieval_precision: float = 0.5,
    ) -> dict:
        """Compute composite confidence score.

        Args:
            eval_scores: Dict with individual evaluation scores.
            retrieval_precision: Retrieval precision score.

        Returns:
            Composite confidence dict with breakdown.
        """
        factual = eval_scores.get("factual_accuracy", 0.5)
        hallucination = eval_scores.get("hallucination_score", 0.5)
        evidence = eval_scores.get("evidence_support", 0.5)
        citation = eval_scores.get("citation_quality", 0.5)

        components = {
            "factual_accuracy": factual,
            "hallucination_inverse": 1.0 - hallucination,
            "evidence_support": evidence,
            "retrieval_precision": retrieval_precision,
            "citation_quality": citation,
        }

        composite = sum(
            components[k] * cls.WEIGHTS[k] for k in cls.WEIGHTS
        )

        # Apply penalty for high hallucination
        if hallucination > 0.5:
            composite *= 0.7  # 30% penalty

        # Apply penalty for very low evidence support
        if evidence < 0.3:
            composite *= 0.8  # 20% penalty

        # Determine confidence tier
        if composite >= 0.8:
            tier = "high"
        elif composite >= 0.5:
            tier = "medium"
        elif composite >= 0.3:
            tier = "low"
        else:
            tier = "very_low"

        # Decision: should the output be accepted?
        accept = composite >= 0.3 and hallucination < 0.7

        return {
            "composite_score": round(composite, 4),
            "tier": tier,
            "accept": accept,
            "components": {k: round(v, 4) for k, v in components.items()},
            "weights": cls.WEIGHTS,
        }
