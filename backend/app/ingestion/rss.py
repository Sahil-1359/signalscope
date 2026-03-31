"""
RSS Feed Reader — fetches and parses RSS/Atom feeds.
"""

from datetime import datetime
from typing import Optional

import feedparser
import httpx
import structlog

logger = structlog.get_logger(__name__)


class RSSEntry:
    """Represents a single RSS feed entry."""

    def __init__(
        self,
        title: str,
        content: str,
        url: str,
        published: Optional[datetime] = None,
        author: Optional[str] = None,
        tags: Optional[list[str]] = None,
    ):
        self.title = title
        self.content = content
        self.url = url
        self.published = published
        self.author = author
        self.tags = tags or []

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "content": self.content,
            "url": self.url,
            "published": self.published.isoformat() if self.published else None,
            "author": self.author,
            "tags": self.tags,
        }


class RSSReader:
    """Fetches and parses RSS/Atom feeds."""

    @staticmethod
    async def fetch_feed(url: str) -> list[RSSEntry]:
        """Fetch and parse an RSS/Atom feed URL.

        Args:
            url: The feed URL to fetch.

        Returns:
            List of parsed feed entries.

        Raises:
            ValueError: If feed cannot be fetched or parsed.
        """
        logger.info("Fetching RSS feed", url=url)

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.get(url)
                response.raise_for_status()
                raw_content = response.text
        except httpx.HTTPError as e:
            logger.error("RSS feed fetch failed", url=url, error=str(e))
            raise ValueError(f"Failed to fetch RSS feed: {e}")

        feed = feedparser.parse(raw_content)

        if feed.bozo and not feed.entries:
            logger.error("RSS parse error", url=url, error=str(feed.bozo_exception))
            raise ValueError(f"Failed to parse RSS feed: {feed.bozo_exception}")

        entries = []
        for entry in feed.entries:
            # Extract content (try various fields)
            content = ""
            if hasattr(entry, "content") and entry.content:
                content = entry.content[0].get("value", "")
            elif hasattr(entry, "summary"):
                content = entry.summary
            elif hasattr(entry, "description"):
                content = entry.description

            # Strip HTML tags for clean text (basic)
            from bs4 import BeautifulSoup
            if content:
                soup = BeautifulSoup(content, "html.parser")
                content = soup.get_text(separator="\n", strip=True)

            # Parse published date
            published = None
            if hasattr(entry, "published_parsed") and entry.published_parsed:
                try:
                    published = datetime(*entry.published_parsed[:6])
                except (TypeError, ValueError):
                    pass

            # Extract tags
            tags = []
            if hasattr(entry, "tags"):
                tags = [t.get("term", "") for t in entry.tags if t.get("term")]

            rss_entry = RSSEntry(
                title=getattr(entry, "title", "Untitled"),
                content=content,
                url=getattr(entry, "link", url),
                published=published,
                author=getattr(entry, "author", None),
                tags=tags,
            )
            entries.append(rss_entry)

        logger.info("RSS feed parsed", url=url, entry_count=len(entries))
        return entries
