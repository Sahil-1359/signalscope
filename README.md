# SignalScope

A production-grade **Autonomous Research & Monitoring Agent** that continuously monitors heterogeneous information sources, extracts structured knowledge, and generates accurate, auditable intelligence reports.

## Architecture

```
Frontend (HTML/CSS/JS + Nginx)
    ↓
FastAPI Backend (REST API)
    ↓
Agent Orchestrator (LangGraph)
    ↓
┌─────────────────────────────────────────────┐
│ Research → Analysis → Knowledge → Reasoning │
│                → Report → Eval              │
└─────────────────────────────────────────────┘
    ↓                    ↓                 ↓
ChromaDB             MongoDB            OpenAI
(vectors)           (metadata)           (LLM)
```

## Quick Start

### Prerequisites
- Docker & Docker Compose
- OpenAI API key

### Setup

```bash
# Clone and configure
cd signalscope
cp backend/.env.example backend/.env
# Edit backend/.env — set OPENAI_API_KEY and JWT_SECRET_KEY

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
| GET | `/api/events` | List events |
| GET | `/api/audit` | View audit log |
| GET | `/health` | Health check |

## Multi-Agent Pipeline

Six specialized agents execute in sequence:

1. **Research Agent** — Vector + tree retrieval
2. **Analysis Agent** — Evidence analysis, finds patterns
3. **Knowledge Agent** — Synthesizes knowledge
4. **Reasoning Agent** — Draws evidence-based conclusions
5. **Report Agent** — Generates structured JSON reports
6. **Eval Agent** — Hallucination detection, quality gating

## Evaluation System

- **LLM-as-Judge** — Scores relevance, accuracy, coherence
- **Hallucination Detection** — Verifies claims against evidence
- **Retrieval Precision** — Measures chunk relevance
- **Confidence Scoring** — Composite score with accept/reject gate

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Frontend | HTML/CSS/JS, Nginx |
| Backend | FastAPI, Python 3.12 |
| AI/LLM | OpenAI (GPT-4o), LangChain |
| Vector DB | ChromaDB |
| Database | MongoDB (Motor async) |
| Queue | Redis + Celery |
| Deployment | Docker Compose |

## Running Tests

```bash
cd backend
pip install pytest pytest-asyncio
pytest tests/ -v
```
