"""Create the dev and test databases if missing.

Run: uv run python -m app.scripts.create_databases
"""

import asyncio
import logging
import sys

import asyncpg
from sqlalchemy.engine import make_url

from app.core.config import get_settings

logger = logging.getLogger(__name__)


async def ensure_database(url: str) -> bool:
    """Create the database named in `url` if it does not exist. Returns True if created."""
    parsed = make_url(url)
    db_name = parsed.database
    if not db_name:
        raise ValueError("Database URL has no database name")
    conn = await asyncpg.connect(
        user=parsed.username,
        password=parsed.password,
        host=parsed.host or "localhost",
        port=parsed.port or 5432,
        database="postgres",
    )
    try:
        exists = await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", db_name)
        if exists:
            logger.info("Database %s already exists", db_name)
            return False
        # Identifiers cannot be bound as parameters; quote safely instead.
        await conn.execute(f'CREATE DATABASE "{db_name.replace(chr(34), chr(34) * 2)}"')
        logger.info("Created database %s", db_name)
        return True
    finally:
        await conn.close()


async def main() -> int:
    settings = get_settings()
    urls = [settings.database_url]
    if settings.test_database_url:
        urls.append(settings.test_database_url)
    try:
        for url in urls:
            await ensure_database(url)
    except (asyncpg.PostgresError, OSError, ValueError) as exc:
        logger.error("Could not create databases: %s", exc)
        return 1
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    sys.exit(asyncio.run(main()))
