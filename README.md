# PersonalRAG

Production-grade personal AI assistant built around advanced RAG. Local-first, multi-tenant, with hybrid retrieval and knowledge graph foundations.

## Architecture

```
┌─────────────┐     ┌──────────────┐     ┌─────────────────┐
│   FastAPI   │────▶│  Orchestrator│────▶│  Hybrid RAG     │
│   Gateway   │     │  (Planning)  │     │  Vector + BM25  │
└─────────────┘     └──────────────┘     └─────────────────┘
       │                    │                      │
       ▼                    ▼                      ▼
┌─────────────┐     ┌──────────────┐     ┌─────────────────┐
│ PostgreSQL  │     │    Memory    │     │  Knowledge      │
│ + pgvector  │     │  (5 types)   │     │  Graph (v3)     │
└─────────────┘     └──────────────┘     └─────────────────┘
```

## Quick Start

### Prerequisites
- Python 3.11+
- PostgreSQL 16 with pgvector extension
- Ollama (for local LLM + embeddings)

### Setup

```bash
# 1. Clone and setup
cp .env.example .env

# 2. Create database
createdb personalrag

# 3. Initialize pgvector
make db-init

# 4. Install Python deps
pip install -e ".[dev]"

# 5. Run
make dev
```

### Optional: Ollama Models
If using Ollama for local models:
```bash
ollama pull nomic-embed-text
ollama pull llama3.2
```

## Services

| Service | Port | Purpose | Required |
|---------|------|---------|----------|
| API | 8000 | FastAPI application | Yes |
| PostgreSQL | 5432 | Primary DB + pgvector | Yes |
| Ollama | 11434 | Local LLM + embeddings | Optional* |
| Redis | 6379 | Cache + event bus | No (in-memory fallback) |
| MinIO | 9000 | Object storage | No (local fs fallback) |

\*Works with any OpenAI-compatible API by changing `OLLAMA_BASE_URL` and model names in `.env`

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/auth/register` | Create account |
| POST | `/api/v1/auth/login` | Get JWT token |
| POST | `/api/v1/workspaces` | Create workspace |
| GET | `/api/v1/workspaces` | List workspaces |
| POST | `/api/v1/documents/upload` | Upload document |
| GET | `/api/v1/documents` | List documents |
| POST | `/api/v1/chat` | Chat with RAG |
| GET | `/api/v1/chat/conversations` | List conversations |

## Running Locally (No Docker)

### Quick Setup

```bash
# 1. Install PostgreSQL and create database
# Download from https://www.postgresql.org/download/
# Then:
createdb personalrag

# 2. Setup Python environment
python -m venv venv
source venv/bin/activate  # or venv\Scripts\activate on Windows
pip install -e ".[dev]"

# 3. Configure environment
cp .env.example .env
# Edit .env with your DATABASE_URL

# 4. Initialize database
psql -U postgres -d personalrag -c "CREATE EXTENSION IF NOT EXISTS vector;"
alembic upgrade head

# 5. Run
python run.py
# OR
make dev
```

### Environment Variables

| Variable | Required | Description |
|----------|----------|-------------|
| DATABASE_URL | Yes | PostgreSQL connection string |
| OLLAMA_BASE_URL | No | LLM API URL (defaults to localhost:11434) |
| EMBEDDING_MODEL | No | Model for embeddings |
| CHAT_MODEL | No | Model for chat |
| MINIO_ENDPOINT | No | Leave empty for local file storage |
| REDIS_URL | No | Leave empty for in-memory mode |

### Minimal .env
```
DATABASE_URL=postgresql+asyncpg://user:pass@localhost:5432/personalrag
OLLAMA_BASE_URL=http://localhost:11434
EMBEDDING_MODEL=nomic-embed-text
CHAT_MODEL=llama3.2
```

## Project Structure

```
PersonalRAG/
├── src/
│   ├── main.py              # FastAPI app entry
│   ├── api/                 # API routes
│   │   ├── deps.py          # Auth dependencies
│   │   └── v1/              # API version 1
│   ├── core/                # Security, logging, events
│   ├── db/                  # Database session & base
│   ├── models/              # SQLAlchemy models
│   ├── schemas/             # Pydantic schemas
│   ├── services/
│   │   ├── embeddings/      # Ollama embeddings
│   │   ├── llm/             # Ollama LLM
│   │   ├── ingestion/       # Parse, chunk, embed pipeline
│   │   ├── retrieval/       # Hybrid search + reranking
│   │   ├── chat/            # Chat with RAG orchestration
│   │   ├── memory/          # Memory lifecycle
│   │   └── storage/         # MinIO object storage
│   └── workers/             # Background workers
├── tests/                   # Test suite
├── config/                  # Settings
├── data/                    # Persistent volumes
├── docker-compose.yml       # Infrastructure
├── Makefile                 # Dev commands
└── pyproject.toml           # Dependencies
```

## Development Roadmap

- [x] Phase 1: Foundation (auth, upload, hybrid RAG, chat)
- [ ] Phase 2: Advanced RAG (hierarchical chunking, query rewriting, reranking)
- [ ] Phase 3: Knowledge (entities, relationships, knowledge graph)
- [ ] Phase 4: Memory (episodic, semantic, preferences, consolidation)
- [ ] Phase 5: Agent (planner, tool calling, multi-step execution)
- [ ] Phase 6: Integrations (email, calendar, cloud drives)
- [ ] Phase 7: Production hardening (evaluation, observability, security)
- [ ] Phase 8: Intelligence layer (proactive assistance, autonomous tasks)
