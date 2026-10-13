"""Seed the database from data-mock/. Idempotent. Run: uv run python -m app.seed"""

import asyncio
import json
import logging
import sys

from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.db import get_engine, get_sessionmaker
from app.seed.runner import SeedPaths, run_seed

logger = logging.getLogger("app.seed")


async def main() -> int:
    settings = get_settings()
    try:
        async with get_sessionmaker()() as session:
            report = await run_seed(session, SeedPaths(), settings.audio_storage_dir,
                                    settings.hr_inbox_address)
            await session.commit()
    except (SQLAlchemyError, OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        logger.error("Seed failed, nothing was committed: %s", exc)
        return 1
    finally:
        await get_engine().dispose()
    report.log_summary()
    logger.info("Seed complete (%d rows rejected)", report.total_rejected)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    sys.exit(asyncio.run(main()))
