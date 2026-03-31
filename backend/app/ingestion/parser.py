"""
Document Parser — extracts text from various file formats.

Supports: PDF, DOCX, TXT, CSV
"""

import csv
import io
from pathlib import Path
from typing import Optional

import structlog

logger = structlog.get_logger(__name__)


class DocumentParser:
    """Parses documents of various formats and extracts text content."""

    SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".csv", ".md"}

    @classmethod
    def parse(cls, file_path: str, content_bytes: Optional[bytes] = None) -> str:
        """Parse a document and return extracted text.

        Args:
            file_path: Path to the file (used to determine format).
            content_bytes: Optional raw bytes (if file is in memory).

        Returns:
            Extracted text content.

        Raises:
            ValueError: If file format is unsupported.
        """
        ext = Path(file_path).suffix.lower()

        if ext not in cls.SUPPORTED_EXTENSIONS:
            raise ValueError(
                f"Unsupported file format: {ext}. "
                f"Supported: {', '.join(cls.SUPPORTED_EXTENSIONS)}"
            )

        if content_bytes is None:
            with open(file_path, "rb") as f:
                content_bytes = f.read()

        parser_map = {
            ".pdf": cls._parse_pdf,
            ".docx": cls._parse_docx,
            ".txt": cls._parse_text,
            ".md": cls._parse_text,
            ".csv": cls._parse_csv,
        }

        parser_fn = parser_map[ext]
        text = parser_fn(content_bytes)

        logger.info(
            "Document parsed",
            file_path=file_path,
            format=ext,
            char_count=len(text),
            word_count=len(text.split()),
        )

        return text

    @staticmethod
    def _parse_pdf(content_bytes: bytes) -> str:
        """Extract text from PDF bytes."""
        try:
            from PyPDF2 import PdfReader

            reader = PdfReader(io.BytesIO(content_bytes))
            pages = []
            for i, page in enumerate(reader.pages):
                text = page.extract_text()
                if text:
                    pages.append(f"[Page {i + 1}]\n{text}")

            return "\n\n".join(pages)
        except Exception as e:
            logger.error("PDF parsing failed", error=str(e))
            raise ValueError(f"Failed to parse PDF: {e}")

    @staticmethod
    def _parse_docx(content_bytes: bytes) -> str:
        """Extract text from DOCX bytes."""
        try:
            from docx import Document

            doc = Document(io.BytesIO(content_bytes))
            paragraphs = [para.text for para in doc.paragraphs if para.text.strip()]
            return "\n\n".join(paragraphs)
        except Exception as e:
            logger.error("DOCX parsing failed", error=str(e))
            raise ValueError(f"Failed to parse DOCX: {e}")

    @staticmethod
    def _parse_text(content_bytes: bytes) -> str:
        """Extract text from TXT/MD bytes."""
        try:
            return content_bytes.decode("utf-8")
        except UnicodeDecodeError:
            return content_bytes.decode("latin-1")

    @staticmethod
    def _parse_csv(content_bytes: bytes) -> str:
        """Extract text from CSV bytes — converts to readable format."""
        try:
            text = content_bytes.decode("utf-8")
        except UnicodeDecodeError:
            text = content_bytes.decode("latin-1")

        reader = csv.reader(io.StringIO(text))
        rows = []
        for row in reader:
            rows.append(" | ".join(row))

        return "\n".join(rows)
