"""Builder for new candidate answers: one step per concern instead of a dozen constructor args."""

from datetime import UTC, datetime
from typing import Self

from app.core.security import content_hash
from app.models import Answer, AnswerSession
from app.models.base import new_id
from app.models.enums import AnswerType, SubmissionState, TranscriptSource


class AnswerBuilder:
    """Usage:

        AnswerBuilder(session).for_question("Q1").with_text("...").with_idempotency_key(key).build()

    The session supplies candidate and role; a new answer is always the counted one.
    """

    def __init__(self, session: AnswerSession) -> None:
        self._session = session
        self._question_id: str | None = None
        self._content: dict[str, object] | None = None
        self._idempotency_key: str | None = None
        self._submitted_at: datetime | None = None

    def for_question(self, question_id: str) -> Self:
        self._question_id = question_id
        return self

    def with_text(self, text: str) -> Self:
        self._content = {"answer_type": AnswerType.TEXT, "transcript": text,
                         "transcript_source": TranscriptSource.CANDIDATE, "audio_path": None,
                         "content_hash": content_hash(text)}
        return self

    def with_audio(self, file_name: str, sha256: str) -> Self:
        """Audio has no transcript yet; the scorer treats it as needing a person."""
        self._content = {"answer_type": AnswerType.AUDIO, "transcript": None, "transcript_source": None,
                         "audio_path": file_name, "content_hash": sha256}
        return self

    def with_idempotency_key(self, key: str) -> Self:
        self._idempotency_key = key
        return self

    def submitted_at(self, moment: datetime) -> Self:
        self._submitted_at = moment
        return self

    def build(self) -> Answer:
        missing = [name for name, value in (("question", self._question_id), ("content", self._content),
                                            ("idempotency key", self._idempotency_key)) if value is None]
        if missing:
            raise ValueError(f"AnswerBuilder is missing: {', '.join(missing)}")
        assert self._content is not None
        return Answer(
            id=new_id(Answer.id_prefix),
            answer_session_id=self._session.id,
            candidate_id=self._session.candidate_id,
            role_id=self._session.role_id,
            question_id=self._question_id,
            submitted_at=self._submitted_at or datetime.now(UTC),
            submission_state=SubmissionState.COUNTED,
            idempotency_key=self._idempotency_key,
            **self._content,
        )
