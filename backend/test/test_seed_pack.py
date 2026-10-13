from datetime import UTC

import pytest

from app.core.text import slugify
from app.models.enums import SubmissionState
from app.seed.pack import (
    assign_submission_states,
    mail_id,
    parse_datetime,
    parse_questions_md,
)
from app.seed.runner import SeedPaths


def test_parse_questions_md_from_data_pack() -> None:
    text = (SeedPaths().pack_dir / "questions.md").read_text(encoding="utf-8")

    roles, questions = parse_questions_md(text)

    assert roles == [
        "Backend Engineer",
        "Sales Executive",
        "Customer Success Associate",
        "Marketing Coordinator",
        "Finance Analyst",
    ]
    assert [q.id for q in questions] == ["Q1", "Q2", "Q3", "Q4", "Q5", "Q6"]
    assert all(set(q.rubric) == {"1", "2", "3", "4"} for q in questions)
    assert questions[0].question_text.startswith("Tell us about a piece of work")


def test_parse_questions_md_rejects_incomplete_rubric() -> None:
    text = "## Q1. A question?\n\n- **1:** a\n- **2:** b\n- **3:** c\n"

    with pytest.raises(ValueError, match="levels 1-4"):
        parse_questions_md(text)


def test_latest_submission_counts_per_question() -> None:
    answers = [
        {"answer_id": "A022", "candidate_id": "C2052", "role": "Sales Executive",
         "question_id": "Q3", "submitted_at": "2026-09-18T17:55:00"},
        {"answer_id": "A023", "candidate_id": "C2052", "role": "Sales Executive",
         "question_id": "Q3", "submitted_at": "2026-09-18T18:15:00"},
        {"answer_id": "A024", "candidate_id": "C2053", "role": "Sales Executive",
         "question_id": "Q3", "submitted_at": "2026-09-18T10:00:00"},
    ]

    states = assign_submission_states(answers)

    assert states == {
        "A022": SubmissionState.SUPERSEDED,
        "A023": SubmissionState.COUNTED,
        "A024": SubmissionState.COUNTED,
    }


def test_slugify_role_names_and_vietnamese_names() -> None:
    assert slugify("Customer Success Associate") == "customer-success-associate"
    assert slugify("Phạm Đức Anh") == "pham-duc-anh"
    assert slugify("  Nguyễn  Thị   Hồng ") == "nguyen-thi-hong"


def test_mail_id_is_deterministic_and_content_based() -> None:
    row = {"received_at": "2026-09-07T09:47:00", "from_address": "a@example.com",
           "subject": "Hi", "body_preview": "x"}

    assert mail_id(row) == mail_id(dict(row))
    assert mail_id(row) != mail_id(row | {"subject": "Hello"})


def test_naive_pack_timestamps_are_treated_as_utc() -> None:
    assert parse_datetime("2026-09-14T10:15:00").tzinfo == UTC
