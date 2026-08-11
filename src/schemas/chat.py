import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1)
    conversation_id: uuid.UUID | None = None
    workspace_id: uuid.UUID
    stream: bool = False
    enable_advanced_rag: bool = True
    enable_rewrite: bool = True
    enable_decomposition: bool = True
    enable_compression: bool = True


class Citation(BaseModel):
    document_id: uuid.UUID
    chunk_id: uuid.UUID
    text: str
    score: float


class ChatResponse(BaseModel):
    message: str
    conversation_id: uuid.UUID
    message_id: uuid.UUID
    citations: list[Citation] = []
    tokens_used: int = 0


class MessageResponse(BaseModel):
    id: uuid.UUID
    role: str
    content: str
    citations: list[dict] = []
    created_at: datetime

    model_config = {"from_attributes": True}


class ConversationResponse(BaseModel):
    id: uuid.UUID
    title: str
    messages: list[MessageResponse] = []
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
