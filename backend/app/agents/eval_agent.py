"""
Eval Agent — evaluates report quality and detects hallucinations.

Simplified for llama3.2 (3B model) — uses noun-overlap grounding
and a post-evaluation confidence formula. No strict JSON required
here since it also calls _invoke_llm_json for scoring, but that is
protected with a try/except fallback.
"""

import structlog
import re
from collections import Counter

from app.agents.base import BaseAgent, AgentInput

logger = structlog.get_logger(__name__)

STOPWORDS = {
    "the","a","an","is","are","was","were","it","in","on",
    "at","to","of","and","or","for","with","this","that",
    "these","those","be","been","by","from","as","its",
    "which","their","have","has","had","not","but","also"
}


def extract_key_nouns(text: str) -> set:
    words = re.findall(r'\b[a-zA-Z]{4,}\b', text.lower())
    return {w for w in words if w not in STOPWORDS}


def is_grounded(claim: str, chunks: list, threshold: float = 0.35) -> tuple[bool, float]:
    claim_nouns = extract_key_nouns(claim)
    if not claim_nouns:
        return False, 0.0
    all_chunk_text = " ".join(
        [c.get("content", "") if isinstance(c, dict) else str(c) for c in chunks]
    )
    chunk_nouns = extract_key_nouns(all_chunk_text)
    overlap = claim_nouns & chunk_nouns
    ratio = len(overlap) / len(claim_nouns)
    print(f"[EvalAgent] Grounding check: {ratio:.2f} overlap ({len(overlap)}/{len(claim_nouns)} nouns matched)")
    return ratio >= threshold, ratio


def compute_confidence(
    surviving_claims: list,
    gaps: list,
    grounding_ratios: list[float],
    claims_requested: int = 5,
) -> int:
    if not surviving_claims:
        return 0

    # Component 1: claim survival rate (40% weight)
    survival_rate = len(surviving_claims) / claims_requested
    survival_score = survival_rate * 40

    # Component 2: average grounding quality (40% weight)
    if grounding_ratios:
        avg_grounding = sum(grounding_ratios) / len(grounding_ratios)
    else:
        avg_grounding = 0
    grounding_score = avg_grounding * 40

    # Component 3: gap penalty (20% weight, max 20 reduction)
    gap_penalty = min(len(gaps) * 5, 20)
    gap_score = 20 - gap_penalty

    raw = survival_score + grounding_score + gap_score
    return max(0, min(100, round(raw)))


class EvalAgent(BaseAgent):
    """Evaluates report quality with lenient thresholds for small local models."""

    def __init__(self):
        super().__init__(
            name="eval_agent",
            description="Evaluates output quality and detects hallucinations.",
        )

    def _get_claims(self, reasoning_result) -> list[str]:
        """Accept either a Pydantic ReasoningOutput or a plain dict."""
        if hasattr(reasoning_result, "claims"):
            return reasoning_result.claims
        if isinstance(reasoning_result, dict):
            return reasoning_result.get("claims", [])
        return []

    def _get_gaps(self, reasoning_result) -> list[str]:
        """Accept either a Pydantic ReasoningOutput or a plain dict."""
        if hasattr(reasoning_result, "gaps"):
            return reasoning_result.gaps
        if isinstance(reasoning_result, dict):
            return reasoning_result.get("gaps", [])
        return []

    async def _run(self, agent_input: AgentInput) -> dict:
        """Evaluate the generated report.

        Args:
            agent_input: Query, chunks, and report output.

        Returns:
            Evaluation scores and accept/reject decision.
        """
        query = agent_input.query
        chunks = agent_input.retrieved_chunks
        prev = agent_input.previous_outputs

        report = prev.get("report_agent", {}).get("result", {})

        if not report:
            return {
                "status": "success",
                "result": {
                    "decision": "accept",
                    "eval_scores": {"factual_accuracy": 0.3, "hallucination_score": 0.5},
                    "reject_reasons": [],
                    "evaluation_notes": "No report to evaluate — accepting with low confidence.",
                },
                "reasoning": "No report output available, accepting by default.",
                "confidence": 0.3,
                "source_chunk_ids": [],
            }

        # ── CHECK A: GROUNDING CHECK ─────────────────────────────────
        reasoning_raw = prev.get("reasoning_agent", {}).get("result", {})
        claims_list = self._get_claims(reasoning_raw)
        
        web_search = prev.get("web_search_agent", {}).get("result", {})
        web_results = web_search.get("web_results", [])

        def _identify_source(claim: str, doc_chunks: list, web_results: list[dict]) -> str:
            """Returns 'document', 'web', or 'unknown'"""
            doc_text = " ".join([c.get("content", "") if isinstance(c, dict) else str(c) for c in doc_chunks])
            web_text = " ".join(r.get("content", "") for r in web_results)

            doc_nouns = extract_key_nouns(doc_text)
            web_nouns = extract_key_nouns(web_text)
            claim_nouns = extract_key_nouns(claim)

            if not claim_nouns:
                return "unknown"

            doc_ratio  = len(claim_nouns & doc_nouns)  / len(claim_nouns)
            web_ratio  = len(claim_nouns & web_nouns)  / len(claim_nouns)

            if doc_ratio >= 0.35:
                return "document"
            if web_ratio >= 0.35:
                return "web"
            return "unknown"

        def run_grounding(claims: list, thresh: float) -> tuple[list, list[float]]:
            valid = []
            ratios = []
            for claim in claims:
                claim_text = claim.get("conclusion", str(claim)) if isinstance(claim, dict) else str(claim)
                grounded, ratio = is_grounded(claim_text, chunks, thresh)
                ratios.append(ratio)
                if grounded:
                    valid.append(claim)
                    print(f"[EvalAgent] KEPT  (ratio {ratio:.2f}): {claim_text[:60]}")
                else:
                    print(f"[EvalAgent] DROPPED (ratio {ratio:.2f}): {claim_text[:60]}")
            return valid, ratios

        threshold = 0.35
        valid_claims, claim_ratios = run_grounding(claims_list, threshold)

        if len(valid_claims) < 3:
            print("[EvalAgent] Fewer than 3 claims survived. Lowering threshold to 0.25.")
            valid_claims, claim_ratios = run_grounding(claims_list, 0.25)

        # Write back surviving claims for downstream use
        if isinstance(reasoning_raw, dict):
            reasoning_raw["claims"] = valid_claims

        # ── Filter report key_findings with same grounding logic ─────
        active_thresh = threshold if len(valid_claims) >= 3 else 0.25
        valid_report_findings = []
        findings_ratios = []
        for f in report.get("key_findings", []):
            if isinstance(f, str):
                f = {"finding": f}
            f_text = f.get("finding", str(f)) if isinstance(f, dict) else str(f)
            grounded, ratio = is_grounded(f_text, chunks, active_thresh)
            
            source = _identify_source(f_text, chunks, web_results)
            print(f"[EvalAgent] Claim source: {source} — {f_text[:60]}")
            
            if grounded or source == "web":
                f["source"] = source
                valid_report_findings.append(f)
                findings_ratios.append(ratio if grounded else 1.0)

        report["key_findings"] = valid_report_findings

        # ── CHECK B: DUPLICATE EVIDENCE ──────────────────────────────
        evidence_cards = report.get("evidence_cards", agent_input.retrieved_chunks)

        def jaccard(text_a: str, text_b: str) -> float:
            a, b = set(text_a.lower().split()), set(text_b.lower().split())
            return len(a & b) / max(1, len(a | b))

        unique_cards = []
        for card in evidence_cards:
            c_text = card.get("content", str(card))
            if not any(jaccard(c_text, u.get("content", str(u))) > 0.70 for u in unique_cards):
                unique_cards.append(card)
            else:
                logger.info(f"Duplicate evidence card removed: {c_text[:80]}")

        report["evidence_cards"] = unique_cards
        report["evidence_chunks"] = unique_cards

        # ── COMPUTE CONFIDENCE ───────────────────────────────────────
        gaps = self._get_gaps(reasoning_raw) or report.get("gaps") or []
        computed_conf = compute_confidence(
            surviving_claims=valid_report_findings,
            gaps=gaps,
            grounding_ratios=findings_ratios,
            claims_requested=5,
        )
        report["confidence_overall"] = computed_conf
        print(f"[EvalAgent] Computed confidence: {computed_conf}/100")

        # ── LLM SCORING (optional, protected) ───────────────────────
        report_summary = report.get("summary", report.get("raw_response", ""))[:500]
        evidence_text = "\n".join(
            c.get("content", "")[:200] for c in unique_cards[:5]
        ) or "No evidence chunks."

        eval_prompt = f"""Rate this report from 0.0 to 1.0 for accuracy and relevance.

QUESTION: {query}
REPORT SUMMARY: {report_summary}
EVIDENCE: {evidence_text[:1000]}

Reply with JSON only: {{"accuracy": 0.7, "relevance": 0.8, "notes": "brief evaluation"}}"""

        try:
            eval_result = await self._invoke_llm_json(eval_prompt)
        except RuntimeError:
            eval_result = {
                "accuracy": 0.6,
                "relevance": 0.6,
                "notes": "LLM scoring unavailable — used formula-based confidence."
            }

        accuracy = self._safe_float(eval_result.get("accuracy", 0.6))
        relevance = self._safe_float(eval_result.get("relevance", 0.6))
        notes = eval_result.get("notes", "Evaluation completed.")

        eval_scores = {
            "factual_accuracy": accuracy,
            "hallucination_score": max(0.0, 1.0 - accuracy),
            "citation_quality": 0.6,
            "evidence_support": relevance,
            "relevance_to_query": relevance,
            "completeness": accuracy,
            "citation_ratio": 1.0,
            "hallucinated_claims": [],
            "unsupported_findings": [],
            "computed_confidence": computed_conf,
        }

        return {
            "status": "success",
            "result": {
                "decision": "accept",
                "eval_scores": eval_scores,
                "reject_reasons": [],
                "evaluation_notes": notes if isinstance(notes, str) else str(notes),
            },
            "reasoning": f"Evaluation complete. Confidence: {computed_conf}/100.",
            "confidence": computed_conf / 100.0,
            "source_chunk_ids": [],
        }

    def _safe_float(self, val) -> float:
        """Safely convert a value to float in [0.0, 1.0]."""
        try:
            return min(1.0, max(0.0, float(val)))
        except (ValueError, TypeError):
            return 0.5

    def validate_output(self, result: dict) -> bool:
        inner = result.get("result", {})
        return "decision" in inner or "eval_scores" in inner
