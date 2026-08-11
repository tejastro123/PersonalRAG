"""
Simple runner for PersonalRAG without Docker.

Prerequisites:
    1. PostgreSQL running with pgvector extension
    2. .env file configured with DATABASE_URL
    3. Python dependencies installed: pip install -e ".[dev]"

Optional:
    - Ollama running locally (or any OpenAI-compatible API)
    - Redis for caching (falls back to in-memory)
    - MinIO/S3 for file storage (falls back to local filesystem)
"""

import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "src.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info",
    )
