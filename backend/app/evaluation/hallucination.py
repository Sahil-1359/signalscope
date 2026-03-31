"""
Hallucination Detector — identifies claims not supported by source evidence.
Uses Ollama (local LLM) — no API keys required.
"""

import structlog

from app.config import get_settings

logger = structlog.get_logger(__name__)


class HallucinationDetector:
    """Detects hallucinated claims in generated outputs."""

    def __init__(self):
        self._llm = None

    def _get_llm(self):
        if self._llm is None:
            from langchain_ollama import ChatOllama
            settings = get_settings()
            self._llm = ChatOllama(
                model=settings.ollama_model,
                base_url=settings.ollama_base_url,
                temperature=0.0,
                num_predict=1024,
            )
        return self._llm

    async def detect(
        self,
        claims: list[str],
        evidence: list[str],
    ) -> dict:
        """Check each claim against available evidence.

        Args:
            claims: List of claims/findings to verify.
            evidence: List of source evidence texts.

        Returns:
            Dict with supported/unsupported claims and hallucination score.
        """
        if not claims:
            return {"hallucination_score": 0.0, "supported": [], "unsupported": [], "uncertain": []}

        evidence_text = "\n".join([f"[{i+1}]: {e[:400]}" for i, e in enumerate(evidence[:10])])
        claims_text = "\n".join([f"{i+1}. {c}" for i, c in enumerate(claims)])

        prompt = f"""You are a strict fact-checker. For each claim below, determine if it is supported by the evidence.

CLAIMS:
{claims_text}

EVIDENCE:
{evidence_text or "No evidence available."}

For each claim, classify as: "supported", "unsupported", or "uncertain".

Return JSON:
{{
    "results": [
        {{"claim": "claim text", "verdict": "supported|unsupported|uncertain", "reasoning": "why"}}
    ],
    "hallucination_score": 0.0-1.0
}}

hallucination_score: 0 = no hallucination, 1 = completely hallucinated"""

        try:
            import json
            llm = self._get_llm()
            result = await llm.ainvoke(prompt)
            raw = result.content.strip()
            if "```json" in raw:
                raw = raw.split("```json")[1].split("```")[0].strip()
            elif "```" in raw:
                raw = raw.split("```")[1].split("```")[0].strip()
            parsed = json.loads(raw)

            results = parsed.get("results", [])
            supported = [r["claim"] for r in results if r.get("verdict") == "supported"]
            unsupported = [r["claim"] for r in results if r.get("verdict") == "unsupported"]
            uncertain = [r["claim"] for r in results if r.get("verdict") == "uncertain"]

            return {
                "hallucination_score": parsed.get("hallucination_score", 0.5),
                "supported": supported,
                "unsupported": unsupported,
                "uncertain": uncertain,
                "details": results,
            }
        except Exception as e:
            logger.error("Hallucination detection failed", error=str(e))
            return {
                "hallucination_score": 0.5,
                "supported": [], "unsupported": [], "uncertain": claims,
                "error": str(e),
            }
