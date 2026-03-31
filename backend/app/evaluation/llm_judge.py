"""
LLM-as-Judge Evaluator — uses Ollama (local LLM) to evaluate output quality.
No API keys required.
"""

from typing import Optional

import structlog

from app.config import get_settings

logger = structlog.get_logger(__name__)


class LLMJudge:
    """Uses a local LLM to evaluate the quality of generated outputs."""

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

    async def evaluate(
        self,
        query: str,
        response: str,
        evidence: list[str],
    ) -> dict:
        """Evaluate a response using LLM-as-judge.

        Args:
            query: Original query.
            response: Generated response text.
            evidence: List of source evidence texts.

        Returns:
            Evaluation scores dict.
        """
        evidence_text = "\n".join([f"[{i+1}]: {e[:300]}" for i, e in enumerate(evidence[:10])])

        prompt = f"""Evaluate the following response on these criteria (0.0-1.0):

QUERY: {query}

RESPONSE: {response[:2000]}

AVAILABLE EVIDENCE:
{evidence_text or "No evidence provided."}

Score each criterion:
1. relevance: How relevant is the response to the query?
2. accuracy: How factually accurate based on evidence?
3. completeness: How thoroughly does it address the query?
4. coherence: How well-organized and logical?
5. citation_quality: Does it properly reference evidence?

Return JSON:
{{"relevance": 0.0, "accuracy": 0.0, "completeness": 0.0, "coherence": 0.0, "citation_quality": 0.0, "overall": 0.0, "notes": ""}}"""

        try:
            import json
            llm = self._get_llm()
            result = await llm.ainvoke(prompt)
            raw = result.content.strip()
            if "```json" in raw:
                raw = raw.split("```json")[1].split("```")[0].strip()
            elif "```" in raw:
                raw = raw.split("```")[1].split("```")[0].strip()
            return json.loads(raw)
        except Exception as e:
            logger.error("LLM judge evaluation failed", error=str(e))
            return {
                "relevance": 0.5, "accuracy": 0.5, "completeness": 0.5,
                "coherence": 0.5, "citation_quality": 0.5, "overall": 0.5,
                "notes": f"Evaluation failed: {e}",
            }
