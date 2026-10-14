"""Answer submission: validation, idempotency, "latest counts" superseding, audio storage, and
queueing AI scoring for the new counted answer."""

import logging
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import Conflict, InvalidInput, NotFound
from app.core.security import content_hash
from app.models import Answer, AnswerSession, Candidate
from app.models.enums import AnswerType, SubmissionState
from app.services.answer_builder import AnswerBuilder
from app.services.audio_storage import AudioStorage, StoredAudio, UploadedFile
from app.services.interview import InterviewService
from app.services.mailer import MockMailer
from app.services.scoring_jobs import ScoringJobService

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SubmitAnswerCommand:
    role_id: str
    question_id: str
    answer_type: AnswerType
    idempotency_key: str
    text: str | None = None
    audio: UploadedFile | None = None


@dataclass(frozen=True)
class SubmissionResult:
    answer: Answer
    created: bool  # False: idempotent replay or identical content already counted


@dataclass(frozen=True)
class _Content:
    transcript: str | None
    audio: StoredAudio | None
    hash: str


class AnswerSubmissionService:
    def __init__(self, db: AsyncSession, interview: InterviewService, storage: AudioStorage,
                 mailer: MockMailer, jobs: ScoringJobService, settings: Settings) -> None:
        self.db = db
        self.interview = interview
        self.storage = storage
        self.mailer = mailer
        self.jobs = jobs
        self.settings = settings

    async def submit(self, candidate: Candidate, command: SubmitAnswerCommand) -> SubmissionResult:
        session = await self.interview.require_session(candidate, command.role_id, open_only=True)
        index = await self._question_index(session.role_id, command.question_id)
        content = await self._read_content(candidate, command)
        try:
            existing = await self._existing(session, command, content)
            if existing is not None:
                self._discard(content)
                return SubmissionResult(existing, created=False)
            answer = await self._store(session, command, content)
            job = await self.jobs.create_for(answer)
            await self.mailer.send(candidate, f"We received your answer to question {index}",
                                   "Your answer arrived safely. You can change it until you submit the interview.")
            await self.db.commit()
        except IntegrityError as exc:
            # A concurrent request for the same key/question won the race.
            await self.db.rollback()
            self._discard(content)
            logger.info("Concurrent answer submission rejected: %s", type(exc.orig).__name__)
            raise Conflict("Another submission for this question is in progress; reload and retry") from exc
        except Exception:
            await self.db.rollback()
            self._discard(content)
            raise
        await self.jobs.dispatch(job)
        logger.info("Answer stored answer_id=%s type=%s job=%s", answer.id, answer.answer_type, job.status.value)
        return SubmissionResult(answer, created=True)

    async def _question_index(self, role_id: str, question_id: str) -> int:
        stack = [q.id for q in await self.interview.question_stack(role_id)]
        if question_id not in stack:
            raise NotFound("This question is not part of the interview for this role")
        return stack.index(question_id) + 1

    async def _read_content(self, candidate: Candidate, command: SubmitAnswerCommand) -> _Content:
        if command.answer_type is AnswerType.TEXT:
            text = (command.text or "").strip()
            if not text:
                raise InvalidInput("The answer is empty")
            if len(text) > self.settings.max_text_answer_chars:
                raise InvalidInput(f"The answer is longer than {self.settings.max_text_answer_chars} characters")
            return _Content(text, None, content_hash(text))
        if command.audio is None:
            raise InvalidInput("Attach an audio file")
        stored = await self.storage.save(command.audio, owner_name=candidate.candidate_name)
        return _Content(None, stored, stored.sha256)

    async def _existing(self, session: AnswerSession, command: SubmitAnswerCommand,
                        content: _Content) -> Answer | None:
        """Replay of the same Idempotency-Key, or identical content already counted: no new row."""
        replay = await self.db.scalar(select(Answer).where(
            Answer.answer_session_id == session.id, Answer.idempotency_key == command.idempotency_key))
        if replay is not None:
            if replay.question_id != command.question_id or replay.content_hash != content.hash:
                raise Conflict("Idempotency-Key was already used for a different answer")
            return replay
        counted = (await self.interview.counted_answers(session.id)).get(command.question_id)
        return counted if counted is not None and counted.content_hash == content.hash else None

    async def _store(self, session: AnswerSession, command: SubmitAnswerCommand, content: _Content) -> Answer:
        previous = (await self.interview.counted_answers(session.id)).get(command.question_id)
        if previous is not None:
            previous.submission_state = SubmissionState.SUPERSEDED
            await self.db.flush()  # free the "one counted answer per question" slot first
        builder = AnswerBuilder(session).for_question(command.question_id)
        if content.audio is not None:
            builder.with_audio(content.audio.file_name, content.audio.sha256)
        else:
            builder.with_text(content.transcript or "")
        answer = builder.with_idempotency_key(command.idempotency_key).build()
        self.db.add(answer)
        await self.db.flush()
        return answer

    def _discard(self, content: _Content) -> None:
        if content.audio is not None:
            self.storage.delete(content.audio.file_name)
