import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import structlog
import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.integration import IntegrationType, SyncedItem
from src.services.integrations.base import BaseIntegration, SyncResult

logger = structlog.get_logger(__name__)


class GitHubIntegration(BaseIntegration):
    integration_type = IntegrationType.GITHUB
    BASE_URL = "https://api.github.com"

    async def test_connection(self) -> bool:
        try:
            token = self.credentials.get("token")
            if not token:
                return False

            async with httpx.AsyncClient() as client:
                response = await client.get(
                    f"{self.BASE_URL}/user",
                    headers=self._headers(),
                )
                return response.status_code == 200

        except Exception as e:
            logger.warning("github_connection_test_failed", error=str(e))
            return False

    async def sync(self, db: AsyncSession, integration_id: str) -> SyncResult:
        items_synced = 0
        errors = []

        try:
            repos = await self._fetch_repos()

            for repo in repos:
                sync_result = await self._sync_repo(db, integration_id, repo)
                items_synced += sync_result

        except Exception as e:
            logger.error("github_sync_failed", error=str(e))
            errors.append(str(e))

        return SyncResult(items_synced=items_synced, errors=errors, last_sync=datetime.utcnow())

    async def to_document(self, item: dict) -> dict | None:
        item_type = item.get("type", "unknown")

        if item_type == "issue":
            return {
                "title": f"[Issue] {item.get('title', 'Untitled')}",
                "content": f"Repository: {item.get('repo', 'Unknown')}\n"
                           f"Issue #{item.get('number', '?')}: {item.get('title', '')}\n"
                           f"State: {item.get('state', 'Unknown')}\n\n"
                           f"{item.get('body', '')}",
                "content_type": "github_issue",
                "metadata": {
                    "repo": item.get("repo"),
                    "number": item.get("number"),
                    "state": item.get("state"),
                },
            }
        elif item_type == "pr":
            return {
                "title": f"[PR] {item.get('title', 'Untitled')}",
                "content": f"Repository: {item.get('repo', 'Unknown')}\n"
                           f"PR #{item.get('number', '?')}: {item.get('title', '')}\n"
                           f"State: {item.get('state', 'Unknown')}\n\n"
                           f"{item.get('body', '')}",
                "content_type": "github_pr",
                "metadata": {
                    "repo": item.get("repo"),
                    "number": item.get("number"),
                    "state": item.get("state"),
                },
            }
        elif item_type == "repo":
            return {
                "title": f"[Repo] {item.get('name', 'Unknown')}",
                "content": f"Repository: {item.get('full_name', 'Unknown')}\n"
                           f"Description: {item.get('description', 'No description')}\n"
                           f"Language: {item.get('language', 'Unknown')}\n"
                           f"Stars: {item.get('stars', 0)}",
                "content_type": "github_repo",
                "metadata": {
                    "full_name": item.get("full_name"),
                    "language": item.get("language"),
                    "stars": item.get("stars"),
                },
            }

        return None

    def _headers(self) -> dict:
        headers = {
            "Accept": "application/vnd.github.v3+json",
            "User-Agent": "PersonalRAG/0.1.0",
        }
        token = self.credentials.get("token")
        if token:
            headers["Authorization"] = f"token {token}"
        return headers

    async def _fetch_repos(self) -> list[dict]:
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{self.BASE_URL}/user/repos",
                headers=self._headers(),
                params={"sort": "updated", "per_page": 30},
            )

            if response.status_code == 200:
                return response.json()
            return []

    async def _sync_repo(self, db: AsyncSession, integration_id: str, repo: dict) -> int:
        count = 0
        repo_name = repo.get("full_name", "")

        existing = await db.execute(
            __import__('src.models.integration', fromlist=['SyncedItem']).SyncedItem.__table__.select().where(
                SyncedItem.integration_id == integration_id,
                SyncedItem.external_id == f"repo:{repo_name}",
            )
        )
        if not existing.fetchone():
            db.add(SyncedItem(
                integration_id=integration_id,
                external_id=f"repo:{repo_name}",
                item_type="github_repo",
                title=repo.get("name", "Unknown"),
                content=repo.get("description", ""),
                metadata_={
                    "full_name": repo_name,
                    "language": repo.get("language"),
                    "stars": repo.get("stargazers_count"),
                },
                source_url=repo.get("html_url"),
            ))
            count += 1

        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{self.BASE_URL}/repos/{repo_name}/issues",
                headers=self._headers(),
                params={"state": "all", "per_page": 20},
            )

            if response.status_code == 200:
                for issue in response.json():
                    if "pull_request" in issue:
                        continue

                    existing = await db.execute(
                        __import__('src.models.integration', fromlist=['SyncedItem']).SyncedItem.__table__.select().where(
                            SyncedItem.integration_id == integration_id,
                            SyncedItem.external_id == f"issue:{issue.get('id')}",
                        )
                    )
                    if existing.fetchone():
                        continue

                    db.add(SyncedItem(
                        integration_id=integration_id,
                        external_id=f"issue:{issue.get('id')}",
                        item_type="github_issue",
                        title=issue.get("title", "Untitled Issue"),
                        content=issue.get("body", ""),
                        metadata_={
                            "repo": repo_name,
                            "number": issue.get("number"),
                            "state": issue.get("state"),
                        },
                        source_url=issue.get("html_url"),
                    ))
                    count += 1

        return count
