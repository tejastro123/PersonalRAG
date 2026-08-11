import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import structlog
import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.integration import IntegrationType, SyncedItem
from src.services.integrations.base import BaseIntegration, SyncResult

logger = structlog.get_logger(__name__)


class CalendarIntegration(BaseIntegration):
    integration_type = IntegrationType.CALENDAR

    async def test_connection(self) -> bool:
        try:
            provider = self.config.get("provider", "caldav")

            if provider == "google":
                return await self._test_google_connection()
            elif provider == "caldav":
                return await self._test_caldav_connection()
            else:
                logger.warning("unknown_calendar_provider", provider=provider)
                return False

        except Exception as e:
            logger.warning("calendar_connection_test_failed", error=str(e))
            return False

    async def sync(self, db: AsyncSession, integration_id: str) -> SyncResult:
        provider = self.config.get("provider", "caldav")

        if provider == "google":
            return await self._sync_google(db, integration_id)
        elif provider == "caldav":
            return await self._sync_caldav(db, integration_id)
        else:
            return SyncResult(items_synced=0, errors=[f"Unknown provider: {provider}"])

    async def to_document(self, item: dict) -> dict | None:
        if not item.get("title"):
            return None

        return {
            "title": item["title"],
            "content": f"Event: {item['title']}\n"
                       f"Start: {item.get('start', 'Unknown')}\n"
                       f"End: {item.get('end', 'Unknown')}\n"
                       f"Location: {item.get('location', 'N/A')}\n\n"
                       f"{item.get('description', '')}",
            "content_type": "calendar_event",
            "metadata": {
                "start": item.get("start"),
                "end": item.get("end"),
                "location": item.get("location"),
            },
        }

    async def _test_google_connection(self) -> bool:
        token = self.credentials.get("access_token")
        if not token:
            return False

        async with httpx.AsyncClient() as client:
            response = await client.get(
                "https://www.googleapis.com/calendar/v3/users/me/calendarList",
                headers={"Authorization": f"Bearer {token}"},
            )
            return response.status_code == 200

    async def _test_caldav_connection(self) -> bool:
        url = self.config.get("url")
        if not url:
            return False

        async with httpx.AsyncClient() as client:
            response = await client.request(
                "PROPFIND",
                url,
                auth=(self.credentials.get("username", ""), self.credentials.get("password", "")),
                headers={"Depth": "0"},
            )
            return response.status_code in (200, 207)

    async def _sync_google(self, db: AsyncSession, integration_id: str) -> SyncResult:
        items_synced = 0
        errors = []

        try:
            token = self.credentials.get("access_token")
            if not token:
                return SyncResult(items_synced=0, errors=["No access token"])

            async with httpx.AsyncClient() as client:
                now = datetime.utcnow().isoformat() + "Z"
                response = await client.get(
                    "https://www.googleapis.com/calendar/v3/calendars/primary/events",
                    headers={"Authorization": f"Bearer {token}"},
                    params={
                        "timeMin": now,
                        "maxResults": 100,
                        "singleEvents": "true",
                        "orderBy": "startTime",
                    },
                )

                if response.status_code != 200:
                    errors.append(f"Google Calendar API error: {response.status_code}")
                    return SyncResult(items_synced=0, errors=errors)

                data = response.json()
                for event in data.get("items", []):
                    event_id = event.get("id", "")
                    existing = await db.execute(
                        __import__('src.models.integration', fromlist=['SyncedItem']).SyncedItem.__table__.select().where(
                            SyncedItem.integration_id == integration_id,
                            SyncedItem.external_id == event_id,
                        )
                    )
                    if existing.fetchone():
                        continue

                    start = event.get("start", {}).get("dateTime", event.get("start", {}).get("date", ""))
                    end = event.get("end", {}).get("dateTime", event.get("end", {}).get("date", ""))

                    db.add(SyncedItem(
                        integration_id=integration_id,
                        external_id=event_id,
                        item_type="calendar_event",
                        title=event.get("summary", "Untitled Event"),
                        content=event.get("description", ""),
                        metadata_={
                            "start": start,
                            "end": end,
                            "location": event.get("location"),
                            "status": event.get("status"),
                        },
                    ))
                    items_synced += 1

        except Exception as e:
            logger.error("google_calendar_sync_failed", error=str(e))
            errors.append(str(e))

        return SyncResult(items_synced=items_synced, errors=errors, last_sync=datetime.utcnow())

    async def _sync_caldav(self, db: AsyncSession, integration_id: str) -> SyncResult:
        items_synced = 0
        errors = []

        try:
            url = self.config.get("url", "")
            async with httpx.AsyncClient() as client:
                now = datetime.utcnow()
                range_start = now.strftime("%Y%m%dT000000Z")
                range_end = (now + timedelta(days=30)).strftime("%Y%m%dT235959Z")

                caldav_url = f"{url}{self.config.get('calendar', 'calendar')}"

                response = await client.request(
                    "REPORT",
                    caldav_url,
                    auth=(self.credentials.get("username", ""), self.credentials.get("password", "")),
                    headers={"Depth": "1"},
                    content=f"""<?xml version="1.0" encoding="utf-8" ?>
                    <c:calendar-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">
                      <d:prop><d:getetag/><c:calendar-data/></d:prop>
                      <c:filter>
                        <c:comp-filter name="VCALENDAR">
                          <c:comp-filter name="VEVENT">
                            <c:time-range start="{range_start}" end="{range_end}"/>
                          </c:comp-filter>
                        </c:comp-filter>
                      </c:filter>
                    </c:calendar-query>""",
                )

                if response.status_code not in (200, 207):
                    errors.append(f"CalDAV error: {response.status_code}")
                    return SyncResult(items_synced=0, errors=errors)

        except Exception as e:
            logger.error("caldav_sync_failed", error=str(e))
            errors.append(str(e))

        return SyncResult(items_synced=items_synced, errors=errors, last_sync=datetime.utcnow())
