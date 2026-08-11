import uuid
from datetime import datetime

from pydantic import BaseModel

from src.models.document import DocumentStatus


class DocumentResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    title: str
    content_type: str
    file_size: int
    status: DocumentStatus
    chunk_count: int
    created_at: datetime
    metadata: dict = {}

    model_config = {"from_attributes": True}


class DocumentUploadResponse(BaseModel):
    document_id: uuid.UUID
    status: DocumentStatus
    message: str
