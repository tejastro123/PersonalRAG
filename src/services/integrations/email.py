import imaplib
import smtplib
import email
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.integration import IntegrationType, SyncedItem
from src.services.integrations.base import BaseIntegration, SyncResult

logger = structlog.get_logger(__name__)


class EmailIntegration(BaseIntegration):
    integration_type = IntegrationType.EMAIL

    async def test_connection(self) -> bool:
        try:
            config = self.config
            if config.get("use_ssl", True):
                mail = imaplib.IMAP4_SSL(config["host"], config.get("port", 993))
            else:
                mail = imaplib.IMAP4(config["host"], config.get("port", 143))

            mail.login(self.credentials["username"], self.credentials["password"])
            mail.logout()
            return True
        except Exception as e:
            logger.warning("email_connection_test_failed", error=str(e))
            return False

    async def sync(self, db: AsyncSession, integration_id: str) -> SyncResult:
        items_synced = 0
        errors = []

        try:
            config = self.config
            if config.get("use_ssl", True):
                mail = imaplib.IMAP4_SSL(config["host"], config.get("port", 993))
            else:
                mail = imaplib.IMAP4(config["host"], config.get("port", 143))

            mail.login(self.credentials["username"], self.credentials["password"])
            mail.select(config.get("folder", "INBOX"))

            status, messages = mail.search(None, "ALL")
            if status != "OK":
                errors.append("Failed to search emails")
                return SyncResult(items_synced=0, errors=errors)

            email_ids = messages[0].split()
            max_emails = config.get("max_emails", 100)
            email_ids = email_ids[-max_emails:]

            for eid in email_ids:
                status, msg_data = mail.fetch(eid, "(RFC822)")
                if status != "OK":
                    continue

                raw_email = msg_data[0][1]
                msg = email.message_from_bytes(raw_email)

                email_data = {
                    "message_id": msg["Message-ID"] or eid.decode(),
                    "subject": msg["Subject"] or "(No Subject)",
                    "from": msg["From"],
                    "to": msg["To"],
                    "date": msg["Date"],
                    "body": self._extract_body(msg),
                }

                doc = await self.to_document(email_data)
                if doc:
                    existing = await db.execute(
                        __import__('src.models.integration', fromlist=['SyncedItem']).SyncedItem.__table__.select().where(
                            SyncedItem.integration_id == integration_id,
                            SyncedItem.external_id == email_data["message_id"],
                        )
                    )
                    if not existing.fetchone():
                        db.add(SyncedItem(
                            integration_id=integration_id,
                            external_id=email_data["message_id"],
                            item_type="email",
                            title=email_data["subject"],
                            content=email_data["body"],
                            metadata_={
                                "from": email_data["from"],
                                "to": email_data["to"],
                                "date": email_data["date"],
                            },
                        ))
                        items_synced += 1

            mail.logout()

        except Exception as e:
            logger.error("email_sync_failed", error=str(e))
            errors.append(str(e))

        return SyncResult(
            items_synced=items_synced,
            errors=errors,
            last_sync=datetime.utcnow(),
        )

    async def to_document(self, item: dict) -> dict | None:
        if not item.get("body"):
            return None

        return {
            "title": item.get("subject", "Email"),
            "content": f"From: {item.get('from', 'Unknown')}\n"
                       f"To: {item.get('to', 'Unknown')}\n"
                       f"Date: {item.get('date', 'Unknown')}\n\n"
                       f"{item['body']}",
            "content_type": "email",
            "metadata": {
                "from": item.get("from"),
                "to": item.get("to"),
                "date": item.get("date"),
            },
        }

    def _extract_body(self, msg) -> str:
        body = ""
        if msg.is_multipart():
            for part in msg.walk():
                if part.get_content_type() == "text/plain":
                    try:
                        body = part.get_payload(decode=True).decode()
                        break
                    except Exception:
                        continue
        else:
            try:
                body = msg.get_payload(decode=True).decode()
            except Exception:
                body = str(msg.get_payload())
        return body

    async def send_email(self, to: str, subject: str, body: str) -> bool:
        try:
            config = self.config

            msg = MIMEMultipart()
            msg["From"] = self.credentials["username"]
            msg["To"] = to
            msg["Subject"] = subject
            msg.attach(MIMEText(body, "plain"))

            if config.get("smtp_use_ssl", True):
                server = smtplib.SMTP_SSL(config["smtp_host"], config.get("smtp_port", 465))
            else:
                server = smtplib.SMTP(config["smtp_host"], config.get("smtp_port", 587))
                server.starttls()

            server.login(self.credentials["username"], self.credentials["password"])
            server.send_message(msg)
            server.quit()

            logger.info("email_sent", to=to, subject=subject)
            return True

        except Exception as e:
            logger.error("email_send_failed", error=str(e))
            return False
