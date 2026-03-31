"""
Agent Orchestrator — coordinates the multi-agent pipeline.

Pipeline: Research → Analysis → Knowledge → WebSearch → Reasoning → Report → Eval

Manages state transitions and data flow between agents.
"""

from datetime import datetime
from typing import Any, TypedDict

import structlog

from app.agents.base import AgentInput, AgentOutput
from app.agents.research import ResearchAgent
from app.agents.analysis import AnalysisAgent
from app.agents.knowledge import KnowledgeAgent
from app.agents.web_search_agent import WebSearchAgent
from app.agents.reasoning import ReasoningAgent
from app.agents.report_agent import ReportAgent
from app.agents.eval_agent import EvalAgent
from app.observability.tracer import get_langfuse

logger = structlog.get_logger(__name__)


class OrchestratorState(TypedDict):
    """State flowing through the agent pipeline."""
    query: str
    context: dict
    retrieved_chunks: list
    tree_summaries: list
    agent_outputs: dict
    agent_trace: list
    final_report: dict
    eval_result: dict
    status: str
    error: str
    memory_context: str    # prepended to ReasoningAgent prompt
    web_results: list      # deposited by WebSearchAgent
    use_web_search: bool   # toggle from QueryRequest
    _trace: Any            # Langfuse trace object


class AgentOrchestrator:
    """Orchestrates the multi-agent pipeline.

    Runs agents in sequence: Research → Analysis → Knowledge →
    Reasoning → Report → Eval, passing outputs between them.
    """

    def __init__(self):
        self.agents = {
            "research_agent": ResearchAgent(),
            "analysis_agent": AnalysisAgent(),
            "knowledge_agent": KnowledgeAgent(),
            "web_search_agent": WebSearchAgent(),
            "reasoning_agent": ReasoningAgent(),
            "report_agent": ReportAgent(),
            "eval_agent": EvalAgent(),
        }
        self.base_pipeline_order = [
            "research_agent",
            "analysis_agent",
            "knowledge_agent",
            "reasoning_agent",
            "report_agent",
            "eval_agent",
        ]
        self.pipeline_with_web = [
            "research_agent",
            "analysis_agent",
            "knowledge_agent",
            "web_search_agent",
            "reasoning_agent",
            "report_agent",
            "eval_agent",
        ]

    async def run(
        self,
        query: str,
        context: dict = None,
        retrieved_chunks: list = None,
        tree_summaries: list = None,
        memory_context: str = "",
        use_web_search: bool = True,
    ) -> OrchestratorState:
        """Execute the full agent pipeline.

        Args:
            query: User's query.
            context: Pre-built context dict.
            retrieved_chunks: Pre-retrieved chunks (optional).
            tree_summaries: Pre-computed tree summaries (optional).

        Returns:
            Final orchestrator state with report and eval results.
        """
        start_time = datetime.utcnow()

        pipeline = self.pipeline_with_web if use_web_search else self.base_pipeline_order

        state: OrchestratorState = {
            "query": query,
            "context": context or {},
            "retrieved_chunks": retrieved_chunks or [],
            "tree_summaries": tree_summaries or [],
            "agent_outputs": {},
            "agent_trace": [],
            "final_report": {},
            "eval_result": {},
            "status": "running",
            "error": "",
            "memory_context": memory_context,
            "web_results": [],
            "use_web_search": use_web_search,
            "_trace": None,
        }

        # Initialize tracing
        lf = get_langfuse()
        if lf:
            session_id = f"sess_{datetime.utcnow().timestamp()}" # mock session_id if not passed
            state["_trace"] = lf.trace(
                name="signalscope_query",
                input={"query": query},
                metadata={"topic": "research"}
            )

        logger.info("Orchestrator pipeline started", query_preview=query[:80])

        for agent_name in pipeline:
            agent = self.agents[agent_name]

            logger.info(f"Running agent", agent=agent_name)

            # Build agent input with accumulated state
            agent_input = AgentInput(
                query=state["query"],
                context=state["context"],
                retrieved_chunks=state["retrieved_chunks"],
                tree_summaries=state["tree_summaries"],
                previous_outputs=state["agent_outputs"],
                metadata={
                    "memory_context": state.get("memory_context", ""),
                    "web_results": state.get("web_results", []),
                    "_trace": state.get("_trace")
                },
            )

            # Execute agent
            try:
                output: AgentOutput = await agent.execute(agent_input)
            except Exception as e:
                logger.error(f"Agent execution failed", agent=agent_name, error=str(e))
                output = AgentOutput(
                    agent_name=agent_name,
                    status="error",
                    errors=[str(e)],
                )

            # Store output
            state["agent_outputs"][agent_name] = {
                "status": output.status,
                "result": output.result,
                "reasoning": output.reasoning,
                "confidence": output.confidence,
                "source_chunk_ids": output.source_chunk_ids,
                "errors": output.errors,
                "duration_ms": output.duration_ms,
            }

            # Add to trace
            state["agent_trace"].append({
                "agent": agent_name,
                "status": output.status,
                "confidence": output.confidence,
                "duration_ms": output.duration_ms,
                "timestamp": output.timestamp,
            })

            # ─── Post-agent Logic ─────────────────────────────────

            # After Research: update retrieved chunks in state
            if agent_name == "research_agent" and output.status == "success":
                research_result = output.result
                chunks = research_result.get("retrieved_chunks", [])
                if chunks:
                    state["retrieved_chunks"] = chunks

            # After WebSearch: pull web_results into top-level state
            if agent_name == "web_search_agent" and output.status == "success":
                state["web_results"] = output.result.get("web_results", [])

            # After Report: store final report
            if agent_name == "report_agent":
                report = output.result or {}
                # Attach web sources to the final report payload
                web_sources = [
                    {"url": r["url"], "snippet": r["content"][:200]}
                    for r in state.get("web_results", [])
                    if r.get("url")
                ]
                report["web_sources"] = web_sources
                state["final_report"] = report

            # After Eval: store eval result and determine final status
            if agent_name == "eval_agent":
                state["eval_result"] = output.result
                decision = output.result.get("decision", "accept")
                if decision == "reject":
                    state["status"] = "rejected"
                    logger.warning(
                        "Report rejected by eval agent",
                        reasons=output.result.get("reject_reasons", []),
                    )
                else:
                    state["status"] = "completed"

            # Stop pipeline on critical error
            if output.status == "error" and agent_name in ("research_agent", "reasoning_agent"):
                state["status"] = "error"
                state["error"] = f"{agent_name} failed: {'; '.join(output.errors)}"
                if agent_name == "reasoning_agent":
                    state["final_report"] = {"error": "Reasoning agent failed to produce valid output. Please retry your query."}
                logger.error("Pipeline halted due to critical agent error", agent=agent_name)
                break

        duration = (datetime.utcnow() - start_time).total_seconds() * 1000
        logger.info(
            "Orchestrator pipeline completed",
            status=state["status"],
            duration_ms=round(duration, 2),
            agents_run=len(state["agent_trace"]),
        )
        
        # Conclude Tracing
        trace = state.get("_trace")
        if trace:
            confidence_overall = state.get("eval_result", {}).get("eval_scores", {}).get("confidence", 0)
            trace.update(
                output={"confidence": confidence_overall, "status": state["status"]},
                metadata={"total_agents": len(state["agent_trace"])}
            )
            # Remove from state dict serialization readiness
            del state["_trace"]

        return state

    async def run_streaming(
        self,
        query: str,
        context: dict = None,
        retrieved_chunks: list = None,
        tree_summaries: list = None,
        memory_context: str = "",
        use_web_search: bool = True,
        fast_mode: bool = False,
    ):
        """Execute the agent pipeline, yielding SSE events after each agent.

        Yields dicts with:
            type='progress'  — an agent started (stage label for the UI)
            type='error'     — a critical agent failed (stream ends)
            type='complete'  — full pipeline succeeded (final report attached)
        """
        STAGE_LABELS = {
            "research_agent":   "Searching knowledge base...",
            "analysis_agent":   "Analyzing evidence...",
            "knowledge_agent":  "Mapping key findings...",
            "web_search_agent": "Searching the web for additional context...",
            "reasoning_agent":  "Reasoning over evidence...",
            "report_agent":     "Synthesizing report...",
            "eval_agent":       "Validating output...",
        }

        if fast_mode:
            pipeline = [
                "research_agent",
                "reasoning_agent",
                "report_agent",
                "eval_agent",
            ]
        else:
            pipeline = self.pipeline_with_web if use_web_search else self.base_pipeline_order

        state: OrchestratorState = {
            "query": query,
            "context": context or {},
            "retrieved_chunks": retrieved_chunks or [],
            "tree_summaries": tree_summaries or [],
            "agent_outputs": {},
            "agent_trace": [],
            "final_report": {},
            "eval_result": {},
            "status": "running",
            "error": "",
            "memory_context": memory_context,
            "web_results": [],
            "use_web_search": use_web_search,
            "_trace": None,
        }

        lf = get_langfuse()
        if lf:
            state["_trace"] = lf.trace(
                name="signalscope_query",
                input={"query": query},
                metadata={"type": "streaming"}
            )

        logger.info("Orchestrator streaming pipeline started", query_preview=query[:80])

        for agent_name in pipeline:
            agent = self.agents[agent_name]

            yield {
                "type": "progress",
                "stage": agent_name,
                "message": STAGE_LABELS.get(agent_name, f"Running {agent_name}..."),
            }

            agent_input = AgentInput(
                query=state["query"],
                context=state["context"],
                retrieved_chunks=state["retrieved_chunks"],
                tree_summaries=state["tree_summaries"],
                previous_outputs=state["agent_outputs"],
                metadata={
                    "memory_context": state.get("memory_context", ""),
                    "web_results": state.get("web_results", []),
                    "_trace": state.get("_trace")
                },
            )

            try:
                output: AgentOutput = await agent.execute(agent_input)
            except Exception as e:
                logger.error("Streaming agent execution failed", agent=agent_name, error=str(e))
                output = AgentOutput(agent_name=agent_name, status="error", errors=[str(e)])

            state["agent_outputs"][agent_name] = {
                "status": output.status,
                "result": output.result,
                "reasoning": output.reasoning,
                "confidence": output.confidence,
                "source_chunk_ids": output.source_chunk_ids,
                "errors": output.errors,
                "duration_ms": output.duration_ms,
            }
            state["agent_trace"].append({
                "agent": agent_name,
                "status": output.status,
                "confidence": output.confidence,
                "duration_ms": output.duration_ms,
                "timestamp": output.timestamp,
            })

            if agent_name == "research_agent" and output.status == "success":
                chunks = output.result.get("retrieved_chunks", [])
                if chunks:
                    state["retrieved_chunks"] = chunks

            if agent_name == "web_search_agent" and output.status == "success":
                state["web_results"] = output.result.get("web_results", [])

            if agent_name == "report_agent":
                report = output.result or {}
                web_sources = [
                    {"url": r["url"], "snippet": r["content"][:200]}
                    for r in state.get("web_results", [])
                    if r.get("url")
                ]
                report["web_sources"] = web_sources
                state["final_report"] = report

            if agent_name == "eval_agent":
                state["eval_result"] = output.result
                state["status"] = "completed"

            if output.status == "error" and agent_name in ("research_agent", "reasoning_agent"):
                state["status"] = "error"
                state["error"] = f"{agent_name} failed: {'; '.join(output.errors)}"
                
                trace = state.get("_trace")
                if trace:
                    trace.update(level="ERROR", status_code="ERROR", output={"error": state["error"]})
                
                yield {
                    "type": "error",
                    "message": state["error"],
                    "failed_agent": agent_name,
                }
                return

        trace = state.get("_trace")
        if trace:
            confidence_overall = state.get("eval_result", {}).get("eval_scores", {}).get("confidence", 0)
            trace.update(
                output={"confidence": confidence_overall, "status": state["status"]},
                metadata={"total_agents": len(state["agent_trace"])}
            )
            
        print("=== FINAL STATE KEYS ===")
        print(list(state.keys()))
        print("=== FINAL REPORT VALUE ===")
        print(state.get("final_report"))
        print("=== END ===")

        yield {
            "type": "complete",
            "report": state.get("final_report", {}),
            "eval_scores": state.get("eval_result", {}).get("eval_scores", {}),
            "agent_trace": state.get("agent_trace", []),
            "status": state.get("status", "completed"),
            "web_sources": state.get("final_report", {}).get("web_sources", []),
        }

    async def run_single_agent(
        self,
        agent_name: str,
        query: str,
        context: dict = None,
        retrieved_chunks: list = None,
    ) -> AgentOutput:
        """Run a single agent independently.

        Args:
            agent_name: Name of the agent to run.
            query: Query string.
            context: Optional context dict.
            retrieved_chunks: Optional pre-retrieved chunks.

        Returns:
            Agent output.
        """
        if agent_name not in self.agents:
            raise ValueError(f"Unknown agent: {agent_name}. Available: {list(self.agents.keys())}")

        agent = self.agents[agent_name]
        agent_input = AgentInput(
            query=query,
            context=context or {},
            retrieved_chunks=retrieved_chunks or [],
        )

        return await agent.execute(agent_input)
