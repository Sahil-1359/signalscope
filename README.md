# SignalScope

A production-grade **Autonomous Research & Monitoring Agent** that continuously monitors heterogeneous information sources, extracts structured knowledge, and generates accurate, auditable intelligence reports.

> Fully local — no closed-source LLMs. Runs on Ollama with open-source models.

## Architecture

```
Frontend (HTML/CSS/JS + Nginx)
    ↓
FastAPI Backend (REST API + SSE Streaming)
    ↓
Agent Orchestrator (LangGraph)
    ↓
┌──────────────────────────────────────────────────────────────┐
│ Research → Analysis → Knowledge → WebSearch → Reasoning      │
│                     → Report → Eval                          │
└──────────────────────────────────────────────────────────────┘
    ↓                    ↓                 ↓
ChromaDB             MongoDB            Ollama
(vectors)           (metadata)      (llama3.2 + nomic-embed-text)
```

## Quick Start

### Prerequisites
- Docker & Docker Compose
- [Ollama](https://ollama.com/) installed and running
- Tavily API key (free tier) — for web search

### Setup

```bash
# Pull required models
ollama pull llama3.2
ollama pull nomic-embed-text

# Clone and configure
cd signalscope
cp backend/.env.example backend/.env
# Edit backend/.env — set TAVILY_API_KEY and JWT_SECRET_KEY

# Run with Docker
docker compose up -d

# Access
# Frontend:  http://localhost:3000
# Backend:   http://localhost:8000
# API docs:  http://localhost:8000/docs
```

### Local Development (No Docker)

```bash
# Backend
cd backend
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env  # Configure .env
uvicorn app.main:app --reload --port 8000

# Frontend — serve static files
cd frontend
python -m http.server 3000
```

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/auth/register` | Register user |
| POST | `/api/auth/login` | Get JWT token |
| POST | `/api/ingest/upload` | Upload file |
| POST | `/api/ingest/url` | Ingest URL |
| POST | `/api/query` | Run intelligence query |
| GET | `/api/reports/{id}` | Get report |
| GET | `/api/reports` | List reports |
| GET | `/api/events` | List events (SSE) |
| GET | `/api/audit` | View audit log |
| GET | `/health` | Health check |

## Multi-Agent Pipeline

Seven specialized agents execute in sequence:

1. **Research Agent** — Vector + tree retrieval from ChromaDB
2. **Analysis Agent** — Evidence analysis, finds patterns
3. **Knowledge Agent** — Synthesizes knowledge graph
4. **WebSearch Agent** — Live web retrieval via Tavily
5. **Reasoning Agent** — Draws evidence-based conclusions
6. **Report Agent** — Generates structured JSON reports
7. **Eval Agent** — Hallucination detection, quality gating

## Evaluation System

- **LLM-as-Judge** — Scores relevance, accuracy, coherence
- **Hallucination Detection** — Verifies claims against source evidence
- **Retrieval Precision** — Measures chunk relevance (top-12 chunks, RRF k=60)
- **Confidence Scoring** — Composite score with accept/reject gate

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Frontend | HTML/CSS/JS, Nginx |
| Backend | FastAPI, Python 3.12, SSE Streaming |
| LLM | Ollama — llama3.2 3B (Q4_K_M quantization) |
| Embeddings | nomic-embed-text v2.0 (1024-dim) via Ollama |
| Orchestration | LangGraph |
| Structured Output | Instructor (Mode.JSON) |
| Vector DB | ChromaDB |
| Database | MongoDB (Motor async) |
| Queue | Redis + Celery |
| Web Search | Tavily API |
| Observability | Langfuse (self-hosted) |
| Deployment | Docker Compose |

## Running Tests

```bash
cd backend
pip install pytest pytest-asyncio
pytest tests/ -v
```
