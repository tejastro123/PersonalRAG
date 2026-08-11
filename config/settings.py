from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Database
    database_url: str = "postgresql+asyncpg://raguser:ragpass@localhost:5432/personalrag"

    # Redis (optional - for caching and events)
    redis_url: str | None = None

    # MinIO
    minio_endpoint: str = "localhost:9000"
    minio_access_key: str = "minioadmin"
    minio_secret_key: str = "minioadmin"
    minio_bucket: str = "documents"
    minio_secure: bool = False

    # Ollama
    ollama_base_url: str = "http://localhost:11434"
    embedding_model: str = "nomic-embed-text"
    chat_model: str = "llama3.2"

    # Auth
    secret_key: str = "change-me-in-production"
    encryption_key: str = "change-me-32-byte-key-in-prod!"
    access_token_expire_minutes: int = 60 * 24 * 7  # 7 days

    # App
    debug: bool = True
    log_level: str = "INFO"
    api_v1_prefix: str = "/api/v1"
    cors_origins: list[str] = ["http://localhost:3000"]

    # RAG
    chunk_size: int = 512
    chunk_overlap: int = 50
    retrieval_top_k: int = 10
    rerank_top_k: int = 5
    embedding_dimension: int = 768  # nomic-embed-text

    # Ingestion
    max_file_size_mb: int = 100
    supported_extensions: list[str] = [
        ".pdf", ".docx", ".doc", ".xlsx", ".xls",
        ".csv", ".md", ".markdown", ".html", ".htm",
        ".txt", ".json", ".xml", ".pptx",
    ]


@lru_cache
def get_settings() -> Settings:
    return Settings()
