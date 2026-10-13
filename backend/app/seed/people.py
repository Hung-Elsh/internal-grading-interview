"""Seed stages for candidates and the hiring pipeline log."""

import json
from datetime import datetime
from pathlib import Path

from app.core.security import generate_token, hash_token
from app.models import Candidate, PipelineLog
from app.models.enums import CvTier, PipelineOutcome
from app.seed.context import SeedContext, Upserter
from app.seed.pack import parse_date


async def seed_pipeline_candidates(ctx: SeedContext, rows: list[dict[str, str]]) -> None:
    """Candidates from pipeline_log.csv. They get an unusable random token until HR issues a link."""
    source = "pipeline_log.csv (candidates)"
    candidates = await Upserter.load(ctx.session, Candidate)
    for row in rows:
        cid, email = row["candidate_id"], row["candidate_email"].strip()
        owner = ctx.candidate_ids_by_email.get(email.lower())
        if owner and owner != cid:
            ctx.report.reject(source, cid, f"email {email} already belongs to {owner}")
            continue
        candidates.put(
            cid,
            {"candidate_name": row["candidate_name"].strip(), "email": email},
            insert_only={"access_token": hash_token(generate_token()), "token_expires_at": None},
        )
        ctx.candidate_ids_by_email[email.lower()] = cid
        ctx.report.imported(source)
    await ctx.refresh_lookups()


async def seed_extra_candidates(ctx: SeedContext, path: Path) -> None:
    """Test candidates with known DEV ONLY magic-link tokens (seed/data/candidates.json)."""
    if not path.exists():
        return
    source = "seed/data/candidates.json"
    candidates = await Upserter.load(ctx.session, Candidate)
    for item in json.loads(path.read_text(encoding="utf-8")).get("candidates", []):
        try:
            values = {
                "candidate_name": item["candidate_name"],
                "email": item["email"],
                "access_token": hash_token(item["token"]),
                "token_expires_at": datetime.fromisoformat(item["token_expires_at"]),
            }
        except (KeyError, ValueError) as exc:
            ctx.report.reject(source, str(item.get("id")), str(exc))
            continue
        candidates.put(item["id"], values)
        ctx.report.imported(source)
    await ctx.refresh_lookups()


async def seed_pipeline_logs(ctx: SeedContext, rows: list[dict[str, str]]) -> None:
    source = "pipeline_log.csv"
    logs = await Upserter.load(ctx.session, PipelineLog)
    known = set(ctx.candidate_ids_by_email.values())
    for row in rows:
        cid = row["candidate_id"]
        try:
            if cid not in known:
                raise ValueError(f"unknown candidate {cid}")
            values = {
                "candidate_id": cid,
                "role_id": ctx.resolve_role(row["role"]),
                "applied_on": parse_date(row["applied_on"]),
                "cv_tier": CvTier(row["cv_tier"]) if row["cv_tier"] else None,
                "invited_on": parse_date(row["invited_on"]),
                "answers_submitted_on": parse_date(row["answers_submitted_on"]),
                "outcome": PipelineOutcome(row["outcome"]),
                "outcome_on": parse_date(row["outcome_on"]),
            }
            if values["applied_on"] is None:
                raise ValueError("applied_on is required")
        except ValueError as exc:
            ctx.report.reject(source, cid, str(exc))
            continue
        logs.put(f"PL-{cid}", values)
        ctx.report.imported(source)
    await ctx.session.flush()
