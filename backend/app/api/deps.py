"""Dependency providers: DB session, Redis, and service instances for endpoints."""

from collections.abc import AsyncIterator

from fastapi import Depends
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_engine, get_sessionmaker
from app.core.redis import get_redis
from app.services.answers import AnswerSubmissionService
from app.services.audio_storage import AudioStorage
from app.services.candidate_links import CandidateLinkService
from app.services.health import HealthService
from app.services.hr_auth import HrAuthService, LoginThrottle
from app.services.hr_results import ResultPublishingService
from app.services.hr_review import HrReviewService
from app.services.hr_scoring import HrScoringService
from app.services.hr_transcripts import HrTranscriptService
from app.services.interview import InterviewService
from app.services.mailer import MockMailer
from app.services.permissions import PermissionService
from app.services.portal_auth import PortalAuthService
from app.services.results import CandidateResultService
from app.services.scoring_jobs import ArqJobQueue, JobQueue, ScoringJobService
from app.services.session import SessionService


async def get_db() -> AsyncIterator[AsyncSession]:
    async with get_sessionmaker()() as session:
        yield session


def redis_client() -> Redis:
    return get_redis()


def get_session_service(redis: Redis = Depends(redis_client)) -> SessionService:
    return SessionService(redis)


def get_permission_service(db: AsyncSession = Depends(get_db)) -> PermissionService:
    return PermissionService(db)


def get_hr_auth_service(db: AsyncSession = Depends(get_db), redis: Redis = Depends(redis_client),
                        sessions: SessionService = Depends(get_session_service),
                        permissions: PermissionService = Depends(get_permission_service)) -> HrAuthService:
    return HrAuthService(db, sessions, permissions, LoginThrottle(redis, get_settings()))


def get_portal_auth_service(db: AsyncSession = Depends(get_db),
                            sessions: SessionService = Depends(get_session_service)) -> PortalAuthService:
    return PortalAuthService(db, sessions)


def get_health_service() -> HealthService:
    return HealthService(get_engine(), get_settings())


def get_mailer(db: AsyncSession = Depends(get_db)) -> MockMailer:
    return MockMailer(db, get_settings())


def get_interview_service(db: AsyncSession = Depends(get_db),
                          mailer: MockMailer = Depends(get_mailer)) -> InterviewService:
    return InterviewService(db, mailer)


def get_audio_storage() -> AudioStorage:
    settings = get_settings()
    return AudioStorage(settings.audio_storage_dir, settings.max_audio_bytes)


def get_job_queue() -> JobQueue:
    return ArqJobQueue()


def get_scoring_job_service(db: AsyncSession = Depends(get_db),
                            queue: JobQueue = Depends(get_job_queue)) -> ScoringJobService:
    return ScoringJobService(db, queue, get_settings())


def get_answer_service(db: AsyncSession = Depends(get_db),
                       interview: InterviewService = Depends(get_interview_service),
                       storage: AudioStorage = Depends(get_audio_storage),
                       mailer: MockMailer = Depends(get_mailer),
                       jobs: ScoringJobService = Depends(get_scoring_job_service)) -> AnswerSubmissionService:
    return AnswerSubmissionService(db, interview, storage, mailer, jobs, get_settings())


def get_hr_review_service(db: AsyncSession = Depends(get_db),
                          interview: InterviewService = Depends(get_interview_service)) -> HrReviewService:
    return HrReviewService(db, interview)


def get_hr_scoring_service(db: AsyncSession = Depends(get_db),
                           review: HrReviewService = Depends(get_hr_review_service)) -> HrScoringService:
    return HrScoringService(db, review, get_settings())


def get_hr_transcript_service(db: AsyncSession = Depends(get_db),
                              review: HrReviewService = Depends(get_hr_review_service),
                              jobs: ScoringJobService = Depends(get_scoring_job_service)) -> HrTranscriptService:
    return HrTranscriptService(db, review, jobs, get_settings())


def get_result_publishing_service(db: AsyncSession = Depends(get_db),
                                  interview: InterviewService = Depends(get_interview_service),
                                  mailer: MockMailer = Depends(get_mailer)) -> ResultPublishingService:
    return ResultPublishingService(db, interview, mailer, get_settings())


def get_candidate_link_service(db: AsyncSession = Depends(get_db),
                               mailer: MockMailer = Depends(get_mailer)) -> CandidateLinkService:
    return CandidateLinkService(db, mailer, get_settings())


def get_result_service(db: AsyncSession = Depends(get_db),
                       interview: InterviewService = Depends(get_interview_service)) -> CandidateResultService:
    return CandidateResultService(db, interview)
