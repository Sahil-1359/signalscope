"""
Web Search Tool — wraps TavilyClient for external knowledge retrieval.
Falls back gracefully if the API key is missing or the call fails.
"""

import structlog

logger = structlog.get_logger(__name__)


def search_web(query: str, max_results: int = 5) -> list[dict]:
    """Search the web using Tavily and return structured results.

    Args:
        query: The search query string.
        max_results: Maximum number of results to return.

    Returns:
        List of result dicts with keys: source, content, url.
        Returns empty list on any failure.
    """
    try:
        from tavily import TavilyClient
        from app.config import get_settings
        settings = get_settings()

        api_key = getattr(settings, "tavily_api_key", None)
        if not api_key:
            logger.warning("TAVILY_API_KEY not set — web search disabled")
            return []

        client = TavilyClient(api_key=api_key)
        response = client.search(
            query=query,
            search_depth="basic",
            max_results=max_results,
            include_answer=True,
        )

        results = []
        # Tavily's synthesized answer comes first — highest signal
        if response.get("answer"):
            results.append({
                "source": "tavily_summary",
                "content": response["answer"],
                "url": None,
            })

        for r in response.get("results", [])[:max_results]:
            results.append({
                "source": r.get("url", "web"),
                "content": r.get("content", ""),
                "url": r.get("url"),
            })

        logger.debug("Web search completed", query_preview=query[:60], results=len(results))
        return results

    except ImportError:
        logger.warning("tavily-python not installed — web search disabled")
        return []
    except Exception as e:
        logger.error("Web search failed", error=str(e))
        return []
