from langfuse import Langfuse
from app.config import get_settings
import time

_client = None

def get_langfuse():
    global _client
    settings = get_settings()
    if _client is None and settings.langfuse_public_key:
        _client = Langfuse(
            public_key=settings.langfuse_public_key,
            secret_key=settings.langfuse_secret_key,
            host=settings.langfuse_host
        )
    return _client

def trace_agent_call(
    trace,
    agent_name: str,
    prompt: str,
    response: str,
    duration_ms: float,
    metadata: dict = None
):
    lf = get_langfuse()
    if not lf or not trace:
        return
    trace.span(
        name=agent_name,
        input={"prompt": prompt[:2000]},
        output={"response": str(response)[:2000]},
        metadata={
            "duration_ms": round(duration_ms),
            **(metadata or {})
        }
    )
