import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import structlog
import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.integration import IntegrationType, SyncedItem
from src.services.integrations.base import BaseIntegration, SyncResult

logger = structlog.get_logger(__name__)


class CloudStorageIntegration(BaseIntegration):
    integration_type = IntegrationType.CLOUD_STORAGE

    async def test_connection(self) -> bool:
        provider = self.config.get("provider", "s3")

        if provider == "s3":
            return await self._test_s3_connection()
        elif provider == "google_drive":
            return await self._test_gdrive_connection()
        else:
            logger.warning("unknown_storage_provider", provider=provider)
            return False

    async def sync(self, db: AsyncSession, integration_id: str) -> SyncResult:
        provider = self.config.get("provider", "s3")

        if provider == "s3":
            return await self._sync_s3(db, integration_id)
        elif provider == "google_drive":
            return await self._sync_gdrive(db, integration_id)
        else:
            return SyncResult(items_synced=0, errors=[f"Unknown provider: {provider}"])

    async def to_document(self, item: dict) -> dict | None:
        if not item.get("name"):
            return None

        return {
            "title": item["name"],
            "content": item.get("content", f"File: {item['name']}\nType: {item.get('mime_type', 'Unknown')}\nSize: {item.get('size', 'Unknown')}"),
            "content_type": "cloud_file",
            "metadata": {
                "provider": item.get("provider"),
                "path": item.get("path"),
                "mime_type": item.get("mime_type"),
                "size": item.get("size"),
            },
        }

    async def _test_s3_connection(self) -> bool:
        try:
            import boto3
            from botocore.config import Config

            client = boto3.client(
                "s3",
                endpoint_url=self.config.get("endpoint_url"),
                aws_access_key_id=self.credentials.get("access_key"),
                aws_secret_access_key=self.credentials.get("secret_key"),
                config=Config(signature_version="s3v4"),
            )
            client.list_buckets()
            return True
        except Exception as e:
            logger.warning("s3_connection_test_failed", error=str(e))
            return False

    async def _test_gdrive_connection(self) -> bool:
        token = self.credentials.get("access_token")
        if not token:
            return False

        async with httpx.AsyncClient() as client:
            response = await client.get(
                "https://www.googleapis.com/drive/v3/about?fields=user",
                headers={"Authorization": f"Bearer {token}"},
            )
            return response.status_code == 200

    async def _sync_s3(self, db: AsyncSession, integration_id: str) -> SyncResult:
        items_synced = 0
        errors = []

        try:
            import boto3
            from botocore.config import Config

            client = boto3.client(
                "s3",
                endpoint_url=self.config.get("endpoint_url"),
                aws_access_key_id=self.credentials.get("access_key"),
                aws_secret_access_key=self.credentials.get("secret_key"),
                config=Config(signature_version="s3v4"),
            )

            bucket = self.config.get("bucket", "documents")
            prefix = self.config.get("prefix", "")

            response = client.list_objects_v2(Bucket=bucket, Prefix=prefix, MaxKeys=100)

            for obj in response.get("Contents", []):
                key = obj["Key"]
                external_id = f"s3:{bucket}/{key}"

                existing = await db.execute(
                    __import__('src.models.integration', fromlist=['SyncedItem']).SyncedItem.__table__.select().where(
                        SyncedItem.integration_id == integration_id,
                        SyncedItem.external_id == external_id,
                    )
                )
                if existing.fetchone():
                    continue

                head = client.head_object(Bucket=bucket, Key=key)

                db.add(SyncedItem(
                    integration_id=integration_id,
                    external_id=external_id,
                    item_type="cloud_file",
                    title=key.split("/")[-1],
                    content="",
                    metadata_={
                        "provider": "s3",
                        "path": key,
                        "mime_type": head.get("ContentType"),
                        "size": obj.get("Size"),
                        "last_modified": obj.get("LastModified").isoformat() if obj.get("LastModified") else None,
                    },
                    source_url=f"s3://{bucket}/{key}",
                ))
                items_synced += 1

        except Exception as e:
            logger.error("s3_sync_failed", error=str(e))
            errors.append(str(e))

        return SyncResult(items_synced=items_synced, errors=errors, last_sync=datetime.utcnow())

    async def _sync_gdrive(self, db: AsyncSession, integration_id: str) -> SyncResult:
        items_synced = 0
        errors = []

        try:
            token = self.credentials.get("access_token")
            if not token:
                return SyncResult(items_synced=0, errors=["No access token"])

            async with httpx.AsyncClient() as client:
                response = await client.get(
                    "https://www.googleapis.com/drive/v3/files",
                    headers={"Authorization": f"Bearer {token}"},
                    params={"pageSize": 100, "fields": "files(id,name,mimeType,size,modifiedTime)"},
                )

                if response.status_code != 200:
                    errors.append(f"Google Drive API error: {response.status_code}")
                    return SyncResult(items_synced=0, errors=errors)

                data = response.json()
                for file in data.get("files", []):
                    external_id = f"gdrive:{file['id']}"

                    from src.models.integration import SyncedItem
                    existing = await db.execute(
                        select(SyncedItem).where(
                            SyncedItem.integration_id == integration_id,
                            SyncedItem.external_id == external_id,
                        )
                    )
                    if existing.fetchone():
                        continue

                    db.add(SyncedItem(
                        integration_id=integration_id,
                        external_id=external_id,
                        item_type="cloud_file",
                        title=file.get("name", "Unknown"),
                        content="",
                        metadata_={
                            "provider": "google_drive",
                            "path": file.get("id"),
                            "mime_type": file.get("mimeType"),
                            "size": file.get("size"),
                            "modified": file.get("modifiedTime"),
                        },
                    ))
                    items_synced += 1

        except Exception as e:
            logger.error("gdrive_sync_failed", error=str(e))
            errors.append(str(e))

        return SyncResult(items_synced=items_synced, errors=errors, last_sync=datetime.utcnow())
