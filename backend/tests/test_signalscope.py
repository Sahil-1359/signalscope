"""
Backend test suite for SignalScope.

Tests cover: ingestion, embeddings, retrieval, agents, evaluation, and API endpoints.
"""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch


# ─── Test: Document Parser ────────────────────────────────────────

class TestDocumentParser:
    """Tests for the document parser."""

    def test_parse_text_file(self):
        from app.ingestion.parser import DocumentParser
        content = b"Hello world. This is a test document."
        result = DocumentParser.parse("test.txt", content)
        assert "Hello world" in result

    def test_parse_csv_file(self):
        from app.ingestion.parser import DocumentParser
        content = b"name,age,city\nAlice,30,NYC\nBob,25,LA"
        result = DocumentParser.parse("data.csv", content)
        assert "Alice" in result
        assert "Bob" in result

    def test_parse_unsupported_format(self):
        from app.ingestion.parser import DocumentParser
        with pytest.raises(ValueError, match="Unsupported"):
            DocumentParser.parse("file.xyz", b"content")

    def test_parse_markdown(self):
        from app.ingestion.parser import DocumentParser
        content = b"# Header\n\nParagraph text."
        result = DocumentParser.parse("doc.md", content)
        assert "Header" in result


# ─── Test: Text Chunker ──────────────────────────────────────────

class TestTextChunker:
    """Tests for the text chunker."""

    def test_empty_text(self):
        from app.ingestion.chunker import TextChunker
        chunker = TextChunker(chunk_size=100, chunk_overlap=20)
        assert chunker.chunk("") == []
        assert chunker.chunk("   ") == []

    def test_short_text_single_chunk(self):
        from app.ingestion.chunker import TextChunker
        chunker = TextChunker(chunk_size=1000, chunk_overlap=100)
        result = chunker.chunk("Short text.")
        assert len(result) >= 1
        assert result[0]["content"] == "Short text."

    def test_long_text_multiple_chunks(self):
        from app.ingestion.chunker import TextChunker
        chunker = TextChunker(chunk_size=50, chunk_overlap=10)
        text = "This is a sentence. " * 20
        result = chunker.chunk(text)
        assert len(result) > 1

    def test_chunk_metadata(self):
        from app.ingestion.chunker import TextChunker
        chunker = TextChunker(chunk_size=100, chunk_overlap=20)
        result = chunker.chunk("Some text here.", {"source": "test"})
        assert result[0]["chunk_index"] == 0

    def test_chunk_has_required_fields(self):
        from app.ingestion.chunker import TextChunker
        chunker = TextChunker(chunk_size=100, chunk_overlap=10)
        result = chunker.chunk("A sample document.")
        for chunk in result:
            assert "content" in chunk
            assert "chunk_index" in chunk
            assert "start_char" in chunk
            assert "end_char" in chunk
            assert "token_count" in chunk


# ─── Test: Agent Base ─────────────────────────────────────────────

class TestAgentBase:
    """Tests for the base agent infrastructure."""

    def test_agent_input_schema(self):
        from app.agents.base import AgentInput
        inp = AgentInput(query="test query")
        assert inp.query == "test query"
        assert inp.context == {}
        assert inp.retrieved_chunks == []

    def test_agent_output_schema(self):
        from app.agents.base import AgentOutput
        out = AgentOutput(agent_name="test_agent")
        assert out.agent_name == "test_agent"
        assert out.status == "success"
        assert 0 <= out.confidence <= 1

    def test_output_confidence_bounds(self):
        from app.agents.base import AgentOutput
        with pytest.raises(Exception):
            AgentOutput(agent_name="test", confidence=1.5)


# ─── Test: Evaluation ────────────────────────────────────────────

class TestConfidenceScorer:
    """Tests for the confidence scoring system."""

    def test_high_confidence(self):
        from app.evaluation.confidence import ConfidenceScorer
        scores = {
            "factual_accuracy": 0.9,
            "hallucination_score": 0.1,
            "evidence_support": 0.9,
            "citation_quality": 0.9,
        }
        result = ConfidenceScorer.compute(scores, retrieval_precision=0.9)
        assert result["composite_score"] > 0.7
        assert result["accept"] is True
        assert result["tier"] == "high"

    def test_low_confidence_rejected(self):
        from app.evaluation.confidence import ConfidenceScorer
        scores = {
            "factual_accuracy": 0.1,
            "hallucination_score": 0.9,
            "evidence_support": 0.1,
            "citation_quality": 0.1,
        }
        result = ConfidenceScorer.compute(scores, retrieval_precision=0.1)
        assert result["composite_score"] < 0.3
        assert result["accept"] is False

    def test_medium_confidence(self):
        from app.evaluation.confidence import ConfidenceScorer
        scores = {
            "factual_accuracy": 0.6,
            "hallucination_score": 0.3,
            "evidence_support": 0.6,
            "citation_quality": 0.5,
        }
        result = ConfidenceScorer.compute(scores, retrieval_precision=0.6)
        assert 0.3 < result["composite_score"] < 0.8
        assert result["accept"] is True


# ─── Test: Prompt Templates ──────────────────────────────────────

class TestPromptTemplates:
    """Tests for prompt template system."""

    def test_system_role_defined(self):
        from app.context.templates import SYSTEM_ROLE
        assert "cautious" in SYSTEM_ROLE
        assert "factual" in SYSTEM_ROLE

    def test_output_schema_structure(self):
        from app.context.templates import OUTPUT_SCHEMA
        assert "summary" in OUTPUT_SCHEMA
        assert "key_findings" in OUTPUT_SCHEMA
        assert "evidence" in OUTPUT_SCHEMA
        assert "recommended_actions" in OUTPUT_SCHEMA
        assert "confidence_overall" in OUTPUT_SCHEMA

    def test_agent_instructions_exist(self):
        from app.context.templates import AGENT_INSTRUCTIONS
        expected_agents = [
            "research_agent", "analysis_agent", "knowledge_agent",
            "reasoning_agent", "report_agent", "eval_agent",
        ]
        for agent in expected_agents:
            assert agent in AGENT_INSTRUCTIONS

    def test_anti_hallucination_rules(self):
        from app.context.templates import ANTI_HALLUCINATION_RULES
        assert "chunk IDs" in ANTI_HALLUCINATION_RULES
        assert "insufficient evidence" in ANTI_HALLUCINATION_RULES
        assert "fabricate" in ANTI_HALLUCINATION_RULES

    def test_context_template_placeholders(self):
        from app.context.templates import CONTEXT_TEMPLATE
        assert "{system_role}" in CONTEXT_TEMPLATE
        assert "{task}" in CONTEXT_TEMPLATE
        assert "{vector_chunks}" in CONTEXT_TEMPLATE
        assert "{tree_summaries}" in CONTEXT_TEMPLATE


# ─── Test: Models ─────────────────────────────────────────────────

class TestModels:
    """Tests for data models."""

    def test_report_output_schema(self):
        from app.models.report import ReportOutput
        output = ReportOutput(
            summary="Test summary",
            key_findings=[],
            evidence=[],
            recommended_actions=["action1"],
            confidence_overall=0.8,
        )
        assert output.summary == "Test summary"
        assert output.confidence_overall == 0.8

    def test_report_confidence_bounds(self):
        from app.models.report import ReportOutput
        with pytest.raises(Exception):
            ReportOutput(confidence_overall=1.5)

    def test_source_model(self):
        from app.models.source import SourceCreate, SourceType
        source = SourceCreate(
            name="Test Source",
            source_type=SourceType.URL,
            uri="https://example.com",
        )
        assert source.source_type == SourceType.URL

    def test_event_model(self):
        from app.models.event import EventCreate, EventType
        event = EventCreate(
            event_type=EventType.DOCUMENT_INGESTED,
            title="Doc ingested",
        )
        assert event.event_type == EventType.DOCUMENT_INGESTED

    def test_audit_log_model(self):
        from app.models.audit_log import AuditLogCreate, AuditAction
        log = AuditLogCreate(
            action=AuditAction.QUERY,
            details="Test query executed",
        )
        assert log.action == AuditAction.QUERY


# ─── Test: Config ─────────────────────────────────────────────────

class TestConfig:
    """Tests for configuration."""

    def test_default_settings(self):
        from app.config import Settings
        settings = Settings()
        assert settings.app_name == "SignalScope"
        assert settings.chunk_size == 1000
        assert settings.chunk_overlap == 200
        assert settings.retrieval_top_k == 10

    def test_jwt_defaults(self):
        from app.config import Settings
        settings = Settings()
        assert settings.jwt_algorithm == "HS256"
        assert settings.jwt_access_token_expire_minutes > 0


# ─── Test: JWT ────────────────────────────────────────────────────

class TestJWT:
    """Tests for JWT token operations."""

    def test_create_and_decode_token(self):
        from app.auth.jwt import create_access_token, decode_access_token
        token = create_access_token({"sub": "testuser"})
        assert token is not None
        payload = decode_access_token(token)
        assert payload is not None
        assert payload["sub"] == "testuser"

    def test_invalid_token(self):
        from app.auth.jwt import decode_access_token
        result = decode_access_token("invalid.token.here")
        assert result is None
