"""Point the app at TEST_DATABASE_URL before any engine is created."""

import os

from app.core.config import Settings, get_settings
from app.core.db import get_engine, get_sessionmaker

TEST_DATABASE_URL = Settings().test_database_url

if TEST_DATABASE_URL:
    os.environ["DATABASE_URL"] = TEST_DATABASE_URL
    get_settings.cache_clear()
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()
