"""
Base Agent — abstract base class for all SignalScope agents.

All agents follow a standard interface:
- execute(state) → updated state
- validate_output(output) → bool
- Structured logging on every action
"""

import json
import re
from abc import ABC, abstractmethod
from datetime import datetime
import structlog
import instructor
from ollama import Client as OllamaClient
from pydantic import BaseModel, Field

from app.observability.tracer import trace_agent_call

logger = structlog.get_logger(__name__)


class AgentInput(BaseModel):
    """Standard input schema for agents."""
    query: str
    context: dict = Field(default_factory=dict)
    retrieved_chunks: list[dict] = Field(default_factory=list)
    tree_summaries: list[dict] = Field(default_factory=list)
    previous_outputs: dict = Field(default_factory=dict)
    metadata: dict = Field(default_factory=dict)


class AgentOutput(BaseModel):
    """Standard output schema for agents."""
    agent_name: str
    status: str = "success"  # success | error | rejected
    result: dict = Field(default_factory=dict)
    reasoning: str = ""
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    source_chunk_ids: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    timestamp: str = Field(default_factory=lambda: datetime.utcnow().isoformat())
    duration_ms: float = 0.0


class BaseAgent(ABC):
    """Abstract base class for all agents."""

    def __init__(self, name: str, description: str = ""):
        self.name = name
        self.description = description
        self._llm = None

    def _get_llm(self):
        """Lazy-load LLM client (Ollama — local, no API key)."""
        if self._llm is None:
            from langchain_ollama import ChatOllama
            from app.config import get_settings
            settings = get_settings()
            self._llm = ChatOllama(
                model=settings.ollama_model,
                base_url=settings.ollama_base_url,
                temperature=settings.ollama_temperature,
                num_predict=settings.ollama_max_tokens,
            )
        return self._llm

    async def execute(self, agent_input: AgentInput) -> AgentOutput:
        """Execute the agent's task.

        Args:
            agent_input: Standardized agent input.

        Returns:
            Standardized agent output.
        """
        start_time = datetime.utcnow()

        logger.info(
            f"Agent executing",
            agent=self.name,
            query_preview=agent_input.query[:80],
        )
        
        # Stash current trace for LLM calls during this agent's run
        self._current_trace = agent_input.metadata.get("_trace")

        try:
            result = await self._run(agent_input)

            # Validate output
            if not self.validate_output(result):
                logger.warning("Agent output validation failed", agent=self.name)
                result["status"] = "rejected"
                result["errors"] = result.get("errors", []) + ["Output validation failed"]

            duration = (datetime.utcnow() - start_time).total_seconds() * 1000

            output = AgentOutput(
                agent_name=self.name,
                status=result.get("status", "success"),
                result=result.get("result", {}),
                reasoning=result.get("reasoning", ""),
                confidence=result.get("confidence", 0.5),
                source_chunk_ids=result.get("source_chunk_ids", []),
                errors=result.get("errors", []),
                duration_ms=round(duration, 2),
            )

            logger.info(
                f"Agent completed",
                agent=self.name,
                status=output.status,
                confidence=output.confidence,
                duration_ms=output.duration_ms,
            )

            return output

        except Exception as e:
            duration = (datetime.utcnow() - start_time).total_seconds() * 1000
            logger.error(f"Agent failed", agent=self.name, error=str(e))

            return AgentOutput(
                agent_name=self.name,
                status="error",
                errors=[str(e)],
                duration_ms=round(duration, 2),
            )

    @abstractmethod
    async def _run(self, agent_input: AgentInput) -> dict:
        """Internal execution logic — implemented by each agent.

        Args:
            agent_input: Agent input data.

        Returns:
            Dict with result, reasoning, confidence, source_chunk_ids.
        """
        pass

    def validate_output(self, result: dict) -> bool:
        """Validate the agent's output meets quality standards.

        Override in subclasses for agent-specific validation.

        Args:
            result: Raw result dict from _run().

        Returns:
            True if output is valid.
        """
        # Base validation: must have some result content
        if not result.get("result"):
            return False
        return True

    async def _invoke_llm(self, prompt: str) -> str:
        """Helper to invoke LLM with error handling.

        Args:
            prompt: Full prompt string.

        Returns:
            LLM response text.
        """
        import time
        llm = self._get_llm()
        
        start = time.time()
        response = await llm.ainvoke(prompt)
        duration = (time.time() - start) * 1000
        
        trace_agent_call(
            trace=getattr(self, "_current_trace", None),
            agent_name=self.name,
            prompt=prompt,
            response=response.content.strip(),
            duration_ms=duration,
            metadata={"model": getattr(self._llm, "model", "unknown")}
        )
        
        return response.content.strip()

    async def _invoke_structured(
        self,
        prompt: str,
        response_model: type[BaseModel],
        system_prompt: str = "",
    ) -> BaseModel:
        """Invoke LLM with Instructor-enforced Pydantic structured output.

        Uses instructor.from_openai() with Mode.JSON so the model cannot
        produce invalid output. Retries are handled internally by Instructor
        (max_retries=3), so no manual JSON loop is needed in callers.

        Args:
            prompt: User-facing prompt.
            response_model: Pydantic model class defining the output schema.
            system_prompt: Optional system prompt string.

        Returns:
            Validated Pydantic model instance.
        """
        from app.config import get_settings
        from openai import AsyncOpenAI
        
        settings = get_settings()

        # Connect to Ollama via OpenAI-compatible endpoint
        base_url = settings.ollama_base_url.rstrip("/") + "/v1"
        client = instructor.from_openai(
            AsyncOpenAI(base_url=base_url, api_key="ollama"),
            mode=instructor.Mode.JSON,
        )
        
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        logger.debug("Instructor structured call", agent=self.name, model=settings.ollama_model)
        import time
        start = time.time()
        result = await client.chat.completions.create(
            model=settings.ollama_model,
            messages=messages,
            response_model=response_model,
            max_retries=3,
        )
        duration = (time.time() - start) * 1000
        logger.debug("Instructor structured call complete", agent=self.name)
        
        trace_agent_call(
            trace=getattr(self, "_current_trace", None),
            agent_name=self.name,
            prompt=str(messages),
            response=result.model_dump_json() if hasattr(result, "model_dump_json") else str(result),
            duration_ms=duration,
            metadata={"model": settings.ollama_model}
        )
        
        return result

    @staticmethod
    def parse_llm_json(raw: str, agent_name: str, attempt: int = 1) -> dict | None:
        """Parse LLM output as JSON with explicit failure signaling.

        Args:
            raw: Raw LLM output string.
            agent_name: Name of the calling agent (for logging).
            attempt: Current attempt number (1-indexed).

        Returns:
            Parsed dict on success, None if parse failed and retries remain.

        Raises:
            RuntimeError: If all 3 attempts exhausted.
        """
        try:
            cleaned = raw.strip()
            if cleaned.startswith("```"):
                cleaned = cleaned.split("```")[1]
                if cleaned.startswith("json"):
                    cleaned = cleaned[4:]
            return json.loads(cleaned)
        except (json.JSONDecodeError, IndexError):
            pass

        # Strategy 2: Find the outermost { ... }
        try:
            brace_start = raw.find("{")
            brace_end = raw.rfind("}")
            if brace_start != -1 and brace_end != -1 and brace_end > brace_start:
                json_str = raw[brace_start:brace_end + 1]
                return json.loads(json_str)
        except json.JSONDecodeError:
            pass

        # Strategy 3: Fix trailing commas
        try:
            cleaned = re.sub(r',\s*([}\]])', r'\1', raw)
            brace_start = cleaned.find("{")
            brace_end = cleaned.rfind("}")
            if brace_start != -1 and brace_end != -1:
                json_str = cleaned[brace_start:brace_end + 1]
                return json.loads(json_str)
        except json.JSONDecodeError:
            pass

        # All parse strategies failed
        if attempt < 3:
            logger.warning(
                f"[{agent_name}] JSON parse failed (attempt {attempt}). Retrying LLM call.",
                agent=agent_name,
                attempt=attempt,
                raw_preview=raw[:200],
            )
            return None  # caller must retry the LLM call
        else:
            logger.error(
                f"[{agent_name}] JSON parse failed after 3 attempts.",
                agent=agent_name,
                raw_output=raw[:500],
            )
            raise RuntimeError(
                f"[{agent_name}] JSON parse failed after 3 attempts. Raw output: {raw[:300]}"
            )

    async def _invoke_llm_json(self, prompt: str) -> dict:
        """Invoke LLM and parse JSON response with up to 3 retries.

        Never silently falls back to raw text. On final failure,
        raises RuntimeError which the agent's execute() catches
        and returns as an error status.

        Args:
            prompt: Prompt that asks for JSON output.

        Returns:
            Parsed JSON dict.

        Raises:
            RuntimeError: If JSON parsing fails after 3 attempts.
        """
        JSON_RETRY_SUFFIX = (
            "\n\nIMPORTANT: Your previous response was not valid JSON. "
            "Return ONLY the JSON object. No preamble, no explanation, "
            "no markdown code fences. Start your response with { and end with }."
        )

        current_prompt = prompt
        for attempt in range(1, 4):
            raw = await self._invoke_llm(current_prompt)
            result = self.parse_llm_json(raw, self.name, attempt)
            if result is not None:
                return result
            # Append retry instruction for next attempt
            current_prompt = prompt + JSON_RETRY_SUFFIX

        # Should not reach here — parse_llm_json raises on attempt 3
        raise RuntimeError(f"[{self.name}] JSON parse exhausted all retries.")
