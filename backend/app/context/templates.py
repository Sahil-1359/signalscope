"""
Prompt Templates — exact templates as specified in the PRD.

Contains system roles, output schemas, and structured prompts
for the agent pipeline.
"""


# ─── System Role (PRD Exact) ─────────────────────────────────────
SYSTEM_ROLE = (
    "You are a cautious, factual AI analyst. "
    "You must only provide answers supported by evidence."
)

# ─── Output JSON Schema (PRD Exact) ──────────────────────────────
OUTPUT_SCHEMA = {
    "summary": "",
    "key_findings": [],
    "evidence": [],
    "recommended_actions": [],
    "confidence_overall": 0,
}

OUTPUT_SCHEMA_DESCRIPTION = """
{
    "summary": "string — comprehensive executive summary",
    "key_findings": [
        {
            "finding": "string — description of finding",
            "confidence": "float 0.0-1.0",
            "source_chunk_ids": ["string — chunk IDs supporting this finding"]
        }
    ],
    "evidence": [
        {
            "chunk_id": "string",
            "content": "string — relevant excerpt",
            "source_document_id": "string",
            "relevance_score": "float 0.0-1.0"
        }
    ],
    "recommended_actions": ["string"],
    "confidence_overall": "float 0.0-1.0"
}
"""

# ─── Context Template ────────────────────────────────────────────
CONTEXT_TEMPLATE = """
=== SYSTEM ROLE ===
{system_role}

=== TASK ===
{task}

=== RETRIEVED EVIDENCE (Vector Search) ===
{vector_chunks}

=== TREE SUMMARIES (Hierarchical Context) ===
{tree_summaries}

=== RECENT EVENTS ===
{recent_events}

=== INSTRUCTIONS ===
{instructions}

=== OUTPUT FORMAT ===
{output_format}
"""

# ─── Per-Agent Instructions ──────────────────────────────────────
AGENT_INSTRUCTIONS = {
    "research_agent": (
        "Retrieve the most relevant evidence chunks from the knowledge base. "
        "Use both vector search and tree-based hierarchical retrieval. "
        "Prioritize quality and relevance over quantity."
    ),
    "analysis_agent": (
        "Analyze the retrieved evidence carefully. Identify key findings, "
        "contradictions, and information gaps. Every finding must cite "
        "specific source chunk IDs. Do not make unsupported claims."
    ),
    "knowledge_agent": (
        "Synthesize knowledge from all available evidence and analysis. "
        "Build a coherent understanding. Identify relationships between "
        "concepts. Flag any information gaps or inconsistencies."
    ),
    "reasoning_agent": (
        "Apply logical reasoning to draw conclusions from the evidence. "
        "Show your reasoning chain step by step. Every conclusion must "
        "be traceable to evidence. If evidence is insufficient, explicitly "
        "state 'insufficient evidence' rather than guessing."
    ),
    "report_agent": (
        "Generate the final structured intelligence report using the exact "
        "output JSON schema. Ensure all findings cite source_chunk_ids. "
        "The confidence_overall score must honestly reflect evidence quality. "
        "Do not fabricate facts or inflate confidence."
    ),
    "eval_agent": (
        "Evaluate the generated report for quality, accuracy, and hallucination. "
        "Check that every finding has supporting evidence citations. "
        "Flag any hallucinated claims. Reject reports that fail quality "
        "thresholds. Be strict."
    ),
}

# ─── Anti-Hallucination Instructions ─────────────────────────────
ANTI_HALLUCINATION_RULES = """
CRITICAL ANTI-HALLUCINATION RULES:
1. Every output must cite source chunk IDs
2. If uncertain → explicitly say "insufficient evidence"  
3. Do NOT fabricate facts not present in the evidence
4. If evidence is contradictory, acknowledge the contradiction
5. Confidence scores must reflect actual evidence quality
6. Prefer saying "I don't know" over making unsupported claims
"""

# ─── Query Prompt ────────────────────────────────────────────────
QUERY_PROMPT = """
{system_role}

You are answering the following query using ONLY the provided evidence.

QUERY: {query}

EVIDENCE:
{evidence}

CONTEXT (Hierarchical Summaries):
{tree_context}

{anti_hallucination_rules}

Respond with a JSON object matching this exact schema:
{output_schema}

Remember: If you cannot answer with available evidence, say so explicitly.
"""
