"""Pure parsing helpers for the data pack (no database access)."""

import csv
import hashlib
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from app.models.enums import SubmissionState

_QUESTION_HEADING = re.compile(r"^## (Q\d+)\.\s+(.+?)\s*$")
_RUBRIC_LINE = re.compile(r"^- \*\*([1-4]):\*\*\s+(.+?)\s*$")
_OPEN_ROLES = re.compile(r"^Open roles:\s*(.+?)\.?\s*$")


@dataclass(frozen=True)
class ParsedQuestion:
    id: str
    question_text: str
    rubric: dict[str, str]


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def parse_questions_md(text: str) -> tuple[list[str], list[ParsedQuestion]]:
    """Return (role names, questions with 1-4 rubric) from questions.md."""
    roles: list[str] = []
    questions: list[ParsedQuestion] = []
    current: tuple[str, str] | None = None
    rubric: dict[str, str] = {}

    def flush() -> None:
        if current is not None:
            if set(rubric) != {"1", "2", "3", "4"}:
                raise ValueError(f"{current[0]}: rubric must define levels 1-4, got {sorted(rubric)}")
            questions.append(ParsedQuestion(current[0], current[1], dict(rubric)))

    for line in text.splitlines():
        if match := _OPEN_ROLES.match(line):
            roles = [r.strip() for r in match.group(1).split(",") if r.strip()]
        elif match := _QUESTION_HEADING.match(line):
            flush()
            current, rubric = (match.group(1), match.group(2)), {}
        elif (match := _RUBRIC_LINE.match(line)) and current is not None:
            rubric[match.group(1)] = match.group(2)
    flush()
    return roles, questions


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def load_answer_files(answers_dir: Path) -> list[dict[str, Any]]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(answers_dir.glob("*.json"))]


def parse_date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def parse_datetime(value: str) -> datetime:
    """Data-pack timestamps are naive; they are treated as UTC."""
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def content_hash(content: str | bytes) -> str:
    data = content.encode("utf-8") if isinstance(content, str) else content
    return hashlib.sha256(data).hexdigest()


def mail_id(row: dict[str, str]) -> str:
    """Deterministic id for an inbox row (the export has none), so re-seeding is idempotent."""
    key = "|".join(row.get(k, "") for k in ("received_at", "from_address", "subject", "body_preview"))
    return "MAIL-" + content_hash(key)[:20]


def assign_submission_states(answers: list[dict[str, Any]]) -> dict[str, SubmissionState]:
    """Latest submission per (candidate, role, question) counts; earlier ones are superseded."""
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for answer in answers:
        groups[(answer["candidate_id"], answer["role"], answer["question_id"])].append(answer)
    states: dict[str, SubmissionState] = {}
    for group in groups.values():
        ordered = sorted(group, key=lambda a: (a["submitted_at"], a["answer_id"]))
        for answer in ordered[:-1]:
            states[answer["answer_id"]] = SubmissionState.SUPERSEDED
        states[ordered[-1]["answer_id"]] = SubmissionState.COUNTED
    return states
