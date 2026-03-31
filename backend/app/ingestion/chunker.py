"""
Text Chunker — splits documents into overlapping chunks for embedding.

Uses recursive character text splitting with configurable
chunk size and overlap.
"""

from typing import Optional

import structlog

from app.config import get_settings

logger = structlog.get_logger(__name__)


class TextChunker:
    """Splits text into overlapping chunks for vector embedding."""

    # Separators used for recursive splitting (in order of preference)
    SEPARATORS = ["\n\n", "\n", ". ", "! ", "? ", "; ", ", ", " ", ""]

    def __init__(
        self,
        chunk_size: Optional[int] = None,
        chunk_overlap: Optional[int] = None,
    ):
        """Initialize chunker with configurable parameters.

        Args:
            chunk_size: Maximum characters per chunk (default from config).
            chunk_overlap: Characters of overlap between chunks.
        """
        settings = get_settings()
        self.chunk_size = chunk_size or settings.chunk_size
        self.chunk_overlap = chunk_overlap or settings.chunk_overlap

    def chunk(self, text: str, metadata: Optional[dict] = None) -> list[dict]:
        """Split text into chunks with metadata.

        Args:
            text: Full document text to split.
            metadata: Optional metadata to attach to each chunk.

        Returns:
            List of chunk dicts with content, index, and character positions.
        """
        if not text or not text.strip():
            return []

        raw_chunks = self._recursive_split(text, self.SEPARATORS)

        # Merge small chunks and enforce overlap
        merged = self._merge_chunks(raw_chunks)

        # Build chunk dicts with positional info
        chunks = []
        current_pos = 0
        for i, chunk_text in enumerate(merged):
            start_char = text.find(chunk_text[:50], max(0, current_pos - self.chunk_overlap))
            if start_char == -1:
                start_char = current_pos

            chunk_dict = {
                "content": chunk_text,
                "chunk_index": i,
                "start_char": start_char,
                "end_char": start_char + len(chunk_text),
                "token_count": len(chunk_text.split()),
                "metadata": metadata or {},
            }
            chunks.append(chunk_dict)
            current_pos = start_char + len(chunk_text) - self.chunk_overlap

        logger.info(
            "Text chunked",
            total_chars=len(text),
            chunk_count=len(chunks),
            avg_chunk_size=len(text) // max(len(chunks), 1),
        )

        return chunks

    def _recursive_split(self, text: str, separators: list[str]) -> list[str]:
        """Recursively split text using preferred separators.

        Args:
            text: Text to split.
            separators: Ordered list of separators to try.

        Returns:
            List of text segments.
        """
        if len(text) <= self.chunk_size:
            return [text.strip()] if text.strip() else []

        if not separators:
            # Force split at chunk_size boundary
            chunks = []
            for i in range(0, len(text), self.chunk_size):
                segment = text[i:i + self.chunk_size].strip()
                if segment:
                    chunks.append(segment)
            return chunks

        separator = separators[0]
        remaining_separators = separators[1:]

        if separator == "":
            return self._recursive_split(text, remaining_separators)

        parts = text.split(separator)
        result = []
        current = ""

        for part in parts:
            candidate = f"{current}{separator}{part}" if current else part
            if len(candidate) <= self.chunk_size:
                current = candidate
            else:
                if current:
                    result.append(current.strip())
                # If the part itself is too large, recursively split it
                if len(part) > self.chunk_size:
                    sub_chunks = self._recursive_split(part, remaining_separators)
                    result.extend(sub_chunks)
                    current = ""
                else:
                    current = part

        if current and current.strip():
            result.append(current.strip())

        return result

    def _merge_chunks(self, chunks: list[str]) -> list[str]:
        """Merge small chunks and add overlap.

        Args:
            chunks: List of text segments.

        Returns:
            List of properly-sized chunks with overlap.
        """
        if not chunks:
            return []

        merged = []
        i = 0

        while i < len(chunks):
            current = chunks[i]

            # Merge with next chunk if current is too small
            while (
                len(current) < self.chunk_size // 2
                and i + 1 < len(chunks)
                and len(current) + len(chunks[i + 1]) <= self.chunk_size
            ):
                i += 1
                current = f"{current}\n{chunks[i]}"

            merged.append(current)
            i += 1

        # Add overlap between consecutive chunks
        if self.chunk_overlap > 0 and len(merged) > 1:
            overlapped = [merged[0]]
            for j in range(1, len(merged)):
                prev = merged[j - 1]
                overlap_text = prev[-self.chunk_overlap:] if len(prev) > self.chunk_overlap else prev
                overlapped.append(f"{overlap_text} {merged[j]}")
            return overlapped

        return merged
