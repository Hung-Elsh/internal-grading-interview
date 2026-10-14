"""Queue AI scoring for counted answers that have no job yet (e.g. after seeding).

Run: uv run python -m app.scripts.enqueue_scoring
Each queued job is one paid Claude API call once the worker picks it up.
"""

import asyncio
import logging

from app.core.config import get_settings
from app.core.db import get_engine, get_sessionmaker
from app.services.scoring_jobs import ArqJobQueue, ScoringJobService

logger = logging.getLogger("enqueue_scoring")


async def main() -> None:
    async with get_sessionmaker()() as db:
        counts = await ScoringJobService(db, ArqJobQueue(), get_settings()).enqueue_missing()
    await get_engine().dispose()
    summary = ", ".join(f"{status.value}={n}" for status, n in counts.items()) or "nothing to do"
    logger.info("New scoring jobs: %s", summary)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    asyncio.run(main())
