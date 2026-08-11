from fastapi import APIRouter

from src.api.v1 import agent, auth, chat, documents, integrations, intelligence, knowledge, memory, production, retrieval, workspaces, health

router = APIRouter()
router.include_router(auth.router, prefix="/auth", tags=["auth"])
router.include_router(workspaces.router, prefix="/workspaces", tags=["workspaces"])
router.include_router(documents.router, prefix="/documents", tags=["documents"])
router.include_router(chat.router, prefix="/chat", tags=["chat"])
router.include_router(retrieval.router, prefix="/retrieval", tags=["retrieval"])
router.include_router(knowledge.router, prefix="/knowledge", tags=["knowledge"])
router.include_router(memory.router, prefix="/memory", tags=["memory"])
router.include_router(agent.router, prefix="/agent", tags=["agent"])
router.include_router(integrations.router, prefix="/integrations", tags=["integrations"])
router.include_router(production.router, prefix="/production", tags=["production"])
router.include_router(intelligence.router, prefix="/intelligence", tags=["intelligence"])
