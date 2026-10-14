"""arq worker for LLM scoring. Run: uv run arq app.worker.WorkerSettings

Each run of `score_answer` takes a job id; the job row in Postgres says what to do. A sweep every
minute re-sends queued jobs that nobody is working on, so a lost Redis message only delays a job.
"""

import logging
from typing import Any

import anthropic
from arq import cron

from app.core.config import Settings, get_settings
from app.core.db import get_engine, get_sessionmaker
from app.core.queue import redis_settings
from app.scorer.claude import ClaudeScorer
from app.services.scoring_jobs import ArqJobQueue, ScoringJobService
from app.services.scoring_runner import ScoringRunner

logger = logging.getLogger(__name__)


def build_scorer(settings: Settings) -> ClaudeScorer:
    # backend/.env is not exported to os.environ, so pass the key; None lets the SDK use its own lookup.
    key = settings.anthropic_api_key.get_secret_value() if settings.anthropic_api_key else None
    headers = {"anthropic-workspace-id": settings.anthropic_workspace_id} if settings.anthropic_workspace_id else None
    # One retry layer only: the job runner retries transient errors with backoff, so the SDK does not.
    client = anthropic.AsyncAnthropic(api_key=key, max_retries=0, timeout=settings.scorer_timeout_seconds,
                                      default_headers=headers)
    return ClaudeScorer(client, settings)


async def startup(ctx: dict[str, Any]) -> None:
    settings = get_settings()
    # arq's CLI already logs its own "arq" logger; give the app and the HTTP client one handler each.
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    for name in ("app", "httpx2"):
        named = logging.getLogger(name)
        named.handlers, named.propagate = [handler], False
        named.setLevel(settings.log_level)
    ctx["scorer"] = build_scorer(settings)

    async def pool() -> Any:
        return ctx["redis"]

    ctx["queue"] = ArqJobQueue(pool)
    logger.info("Scoring worker started model=%s effort=%s", settings.scorer_model, settings.scorer_effort)


async def shutdown(ctx: dict[str, Any]) -> None:
    await ctx["scorer"].client.close()
    await get_engine().dispose()


async def score_answer(ctx: dict[str, Any], job_id: str) -> str | None:
    settings = get_settings()
    async with get_sessionmaker()() as db:
        runner = ScoringRunner(db, ScoringJobService(db, ctx["queue"], settings), ctx["scorer"], settings)
        status = await runner.run(job_id)
    return status.value if status else None


async def requeue_stale(ctx: dict[str, Any]) -> int:
    async with get_sessionmaker()() as db:
        count = await ScoringJobService(db, ctx["queue"], get_settings()).requeue_stale()
    if count:
        logger.info("Re-sent %d queued scoring job(s)", count)
    return count


class WorkerSettings:
    functions = [score_answer]
    cron_jobs = [cron(requeue_stale, minute=set(range(60)), run_at_startup=True)]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = redis_settings()
    max_tries = 1  # retries are decided by the runner from the job row, not by arq
    job_timeout = int(get_settings().scorer_timeout_seconds * 2) + 60  # two calls (re-ask) + margin
    max_jobs = 4
