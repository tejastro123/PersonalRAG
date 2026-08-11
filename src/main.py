import structlog
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from config.settings import get_settings
from src.api.v1 import router as api_v1_router
from src.core.events import event_bus
from src.core.logging import configure_logging
from src.db.session import close_db, init_db

logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    await init_db()
    await event_bus.connect()
    logger.info("PersonalRAG API started")
    yield
    await event_bus.disconnect()
    await close_db()
    logger.info("PersonalRAG API stopped")


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title="PersonalRAG",
        description="Production-grade personal AI assistant with advanced RAG",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_v1_router, prefix=settings.api_v1_prefix)

    @app.get("/health")
    async def health_check():
        return {"status": "healthy", "version": "0.1.0"}

    return app


app = create_app()
