from datetime import UTC, datetime

import pytest

from app.core.security import content_hash
from app.models import AnswerSession
from app.services.answer_builder import AnswerBuilder

SESSION = AnswerSession(id="ses_1", candidate_id="C1", role_id="sales-executive",
                        open_at=datetime(2026, 10, 1, tzinfo=UTC))


def test_text_answer_takes_candidate_and_role_from_the_session() -> None:
    answer = AnswerBuilder(SESSION).for_question("Q1").with_text("hello").with_idempotency_key("k1").build()

    assert (answer.answer_session_id, answer.candidate_id, answer.role_id) == ("ses_1", "C1", "sales-executive")
    assert (answer.question_id, answer.answer_type, answer.transcript) == ("Q1", "text", "hello")
    assert (answer.transcript_source, answer.audio_path) == ("candidate", None)
    assert answer.content_hash == content_hash("hello")
    assert answer.submission_state == "counted" and answer.id.startswith("ans_")


def test_audio_answer_has_no_transcript() -> None:
    moment = datetime(2026, 10, 14, 9, 0, tzinfo=UTC)

    answer = (AnswerBuilder(SESSION).for_question("Q2").with_audio("lan-20261014090000.m4a", "ab" * 32)
              .with_idempotency_key("k2").submitted_at(moment).build())

    assert (answer.answer_type, answer.transcript, answer.transcript_source) == ("audio", None, None)
    assert (answer.audio_path, answer.content_hash, answer.submitted_at) == (
        "lan-20261014090000.m4a", "ab" * 32, moment)


def test_last_content_step_wins() -> None:
    answer = (AnswerBuilder(SESSION).for_question("Q1").with_audio("x.m4a", "00" * 32).with_text("final")
              .with_idempotency_key("k").build())

    assert (answer.answer_type, answer.audio_path) == ("text", None)


@pytest.mark.parametrize("builder,missing", [
    (AnswerBuilder(SESSION).with_text("x").with_idempotency_key("k"), "question"),
    (AnswerBuilder(SESSION).for_question("Q1").with_idempotency_key("k"), "content"),
    (AnswerBuilder(SESSION).for_question("Q1").with_text("x"), "idempotency key"),
])
def test_build_refuses_incomplete_answers(builder: AnswerBuilder, missing: str) -> None:
    with pytest.raises(ValueError, match=missing):
        builder.build()
