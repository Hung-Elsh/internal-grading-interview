"""FastAPI application entry point. Run: uv run uvicorn app.main:app --reload"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import health
from app.core.config import get_settings
from app.core.db import get_engine
from app.core.middleware import register_middleware


def configure_logging() -> None:
    logging.basicConfig(
        level=get_settings().log_level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    configure_logging()
    yield
    await get_engine().dispose()


app = FastAPI(title="Internal Grading Interview API", version="0.1.0", lifespan=lifespan)
register_middleware(app, get_settings())
app.include_router(health.router, prefix="/api")
