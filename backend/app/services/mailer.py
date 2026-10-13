"""Candidate notifications. MOCK: mails are recorded in the `mails` table, never sent."""

import logging
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models import Candidate, Mail

logger = logging.getLogger(__name__)


class MockMailer:
    """Records outgoing mail with is_mock=True. Subclass and override `deliver` to send for real."""

    def __init__(self, db: AsyncSession, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    async def send(self, candidate: Candidate, subject: str, body: str) -> Mail:
        mail = Mail(
            received_at=datetime.now(UTC),
            from_address=self.settings.hr_inbox_address,
            to_address=candidate.email,
            subject=subject[:100],
            body_preview=body,
            is_mock=True,
        )
        self.db.add(mail)
        await self.deliver(mail)
        return mail

    async def deliver(self, mail: Mail) -> None:
        # Subject only: keep recipient addresses (personal data) out of logs.
        logger.info("MOCK EMAIL (not sent) subject=%r", mail.subject)
