"""Seed stages for scoring sheets, HR reference scores, and inbox mails."""

from sqlalchemy import select

from app.models import Answer, HrReferenceScore, Mail, ScoringSheet
from app.seed.context import SeedContext, Upserter
from app.seed.pack import mail_id, parse_date, parse_datetime


def _resolve_user_email(ctx: SeedContext, email: str) -> str:
    try:
        return ctx.user_ids_by_email[email.strip().lower()]
    except KeyError:
        raise ValueError(f"unknown HR user {email!r}") from None


def _score(value: str) -> int:
    score = int(value)
    if not 1 <= score <= 4:
        raise ValueError(f"score {score} outside 1-4")
    return score


async def seed_scoring_sheets(ctx: SeedContext, rows: list[dict[str, str]]) -> None:
    source = "scoring_sheet.csv"
    sheets = await Upserter.load(ctx.session, ScoringSheet)
    known_candidates = set(ctx.candidate_ids_by_email.values())
    for row in rows:
        try:
            if row["candidate_id"] not in known_candidates:
                raise ValueError(f"unknown candidate {row['candidate_id']}")
            if row["question_id"] not in ctx.question_ids:
                raise ValueError(f"unknown question {row['question_id']}")
            values = {
                "candidate_id": row["candidate_id"],
                "role_id": ctx.resolve_role(row["role"]),
                "question_id": row["question_id"],
                "scored_on": parse_date(row["scored_on"]),
                "scorer_1": _resolve_user_email(ctx, row["scorer_1"]),
                "score_1": _score(row["score_1"]),
                "scorer_2": _resolve_user_email(ctx, row["scorer_2"]),
                "score_2": _score(row["score_2"]),
            }
        except ValueError as exc:
            ctx.report.reject(source, row.get("answer_ref", "?"), str(exc))
            continue
        sheets.put(row["answer_ref"], values)
        ctx.report.imported(source)
    await ctx.session.flush()


async def seed_reference_scores(ctx: SeedContext, rows: list[dict[str, str]]) -> None:
    source = "hr_reference_scores.csv"
    refs = await Upserter.load(ctx.session, HrReferenceScore)
    answer_ids = set((await ctx.session.scalars(select(Answer.id))).all())
    for row in rows:
        try:
            if row["answer_id"] not in answer_ids:
                raise ValueError(f"unknown answer {row['answer_id']}")
            if row["question_id"] not in ctx.question_ids:
                raise ValueError(f"unknown question {row['question_id']}")
            hr_id = ctx.user_ids_by_name.get(row["scored_by"].strip().casefold())
            if hr_id is None:
                raise ValueError(f"scored_by {row['scored_by']!r} does not match an HR user")
            values = {"answer_id": row["answer_id"], "question_id": row["question_id"],
                      "hr_id": hr_id, "score": _score(row["score"])}
        except ValueError as exc:
            ctx.report.reject(source, row.get("answer_id", "?"), str(exc))
            continue
        refs.put(f"REF-{row['answer_id']}", values)
        ctx.report.imported(source)
    await ctx.session.flush()


async def seed_mails(ctx: SeedContext, rows: list[dict[str, str]], hr_inbox_address: str) -> None:
    """HR inbox export. sender_id is optional: set only when the sender is a known candidate."""
    source = "inbox_export.csv"
    mails = await Upserter.load(ctx.session, Mail)
    for row in rows:
        row_id = mail_id(row)
        try:
            values = {
                "received_at": parse_datetime(row["received_at"]),
                "sender_id": ctx.candidate_ids_by_email.get(row["from_address"].strip().lower()),
                "from_address": row["from_address"].strip(),
                "to_address": hr_inbox_address,
                "subject": row["subject"],
                "body_preview": row.get("body_preview") or None,
            }
        except (KeyError, ValueError) as exc:
            ctx.report.reject(source, row_id, str(exc))
            continue
        mails.put(row_id, values)
        ctx.report.imported(source)
    await ctx.session.flush()
