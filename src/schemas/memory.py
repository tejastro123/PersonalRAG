import uuid
from datetime import datetime

from pydantic import BaseModel

from src.models.memory import MemoryType


class MemoryResponse(BaseModel):
    id: uuid.UUID
    memory_type: MemoryType
    content: str
    importance: float
    source: str | None
    created_at: datetime

    model_config = {"from_attributes": True}
