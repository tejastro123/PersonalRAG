import io
from typing import Any

import boto3
import structlog
from botocore.config import Config

from config.settings import get_settings

logger = structlog.get_logger(__name__)


class LocalFileStorage:
    """Fallback storage using local filesystem."""

    def __init__(self, base_path: str = "./data/files"):
        self.base_path = base_path
        import os
        os.makedirs(base_path, exist_ok=True)

    def _full_path(self, key: str) -> str:
        import os
        return os.path.join(self.base_path, key.replace("/", os.sep))

    async def upload(self, key: str, content: bytes, content_type: str = "application/octet-stream"):
        import os
        path = self._full_path(key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(content)
        logger.info("uploaded_file_local", key=key, size=len(content))

    async def download(self, key: str) -> bytes:
        import os
        path = self._full_path(key)
        if not os.path.exists(path):
            raise FileNotFoundError(f"File not found: {key}")
        with open(path, "rb") as f:
            return f.read()

    async def delete(self, key: str):
        import os
        path = self._full_path(key)
        if os.path.exists(path):
            os.remove(path)
        logger.info("deleted_file_local", key=key)

    async def exists(self, key: str) -> bool:
        import os
        return os.path.exists(self._full_path(key))


class MinIOStorageService:
    def __init__(self):
        self.settings = get_settings()
        self._client = None
        self._bucket = self.settings.minio_bucket
        self._local = None

        if not self.settings.minio_endpoint:
            self._local = LocalFileStorage()
            logger.info("using_local_file_storage")

    def _get_client(self):
        if self._client is None:
            self._client = boto3.client(
                "s3",
                endpoint_url=f"{'https' if self.settings.minio_secure else 'http'}://{self.settings.minio_endpoint}",
                aws_access_key_id=self.settings.minio_access_key,
                aws_secret_access_key=self.settings.minio_secret_key,
                config=Config(signature_version="s3v4"),
            )
            self._ensure_bucket()
        return self._client

    def _ensure_bucket(self):
        try:
            self._client.head_bucket(Bucket=self._bucket)
        except Exception:
            self._client.create_bucket(Bucket=self._bucket)
            logger.info("created_bucket", bucket=self._bucket)

    async def upload(self, key: str, content: bytes, content_type: str = "application/octet-stream"):
        if self._local:
            return await self._local.upload(key, content, content_type)
        client = self._get_client()
        client.put_object(
            Bucket=self._bucket,
            Key=key,
            Body=content,
            ContentType=content_type,
        )
        logger.info("uploaded_file", key=key, size=len(content))

    async def download(self, key: str) -> bytes:
        if self._local:
            return await self._local.download(key)
        client = self._get_client()
        response = client.get_object(Bucket=self._bucket, Key=key)
        return response["Body"].read()

    async def delete(self, key: str):
        if self._local:
            return await self._local.delete(key)
        client = self._get_client()
        client.delete_object(Bucket=self._bucket, Key=key)
        logger.info("deleted_file", key=key)

    async def exists(self, key: str) -> bool:
        if self._local:
            return await self._local.exists(key)
        client = self._get_client()
        try:
            client.head_object(Bucket=self._bucket, Key=key)
            return True
        except Exception:
            return False


storage_service = MinIOStorageService()
