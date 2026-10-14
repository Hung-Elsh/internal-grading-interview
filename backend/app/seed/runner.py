"""Run all seed stages in dependency order: data pack first, then app-owned seed/data."""

from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import BACKEND_DIR
from app.seed.answers import seed_answers, seed_scoring_jobs
from app.seed.catalog import seed_extra_questions, seed_pack_questions, seed_users
from app.seed.context import SeedContext
from app.seed.pack import load_answer_files, read_csv
from app.seed.people import seed_extra_candidates, seed_pipeline_candidates, seed_pipeline_logs
from app.seed.records import seed_mails, seed_reference_scores, seed_scoring_sheets
from app.seed.report import SeedReport

DATA_DIR = BACKEND_DIR.parent / "data-mock"


@dataclass(frozen=True)
class SeedPaths:
    pack_dir: Path = DATA_DIR / "business-systems-pack"
    extra_dir: Path = Path(__file__).resolve().parent / "data"  # app-owned mock data


async def run_seed(session: AsyncSession, paths: SeedPaths, audio_dir: Path,
                   hr_inbox_address: str) -> SeedReport:
    """Seed everything inside the caller's transaction. Caller commits or rolls back."""
    ctx = SeedContext(session)
    await ctx.refresh_lookups()
    pack, extra = paths.pack_dir, paths.extra_dir
    pipeline_rows = read_csv(pack / "pipeline_log.csv")

    await seed_pack_questions(ctx, pack / "questions.md")
    await seed_extra_questions(ctx, extra / "questions.json")
    # Users before score files: scorer emails and "CTO" must resolve to HR users.
    await seed_users(ctx, extra / "users.json")
    await seed_pipeline_candidates(ctx, pipeline_rows)
    await seed_extra_candidates(ctx, extra / "candidates.json")
    await seed_pipeline_logs(ctx, pipeline_rows)
    raw_answers = load_answer_files(pack / "answers")
    await seed_answers(ctx, raw_answers, pack / "answers", audio_dir)
    await seed_scoring_jobs(ctx, [str(a.get("answer_id")) for a in raw_answers])
    await seed_scoring_sheets(ctx, read_csv(pack / "scoring_sheet.csv"))
    await seed_reference_scores(ctx, read_csv(pack / "hr_reference_scores.csv"))
    await seed_mails(ctx, read_csv(pack / "inbox_export.csv"), hr_inbox_address)
    return ctx.report
