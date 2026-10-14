"""HR endpoints: answer tree and detail, audio download, transcripts, scoring, AI scoring jobs,
candidates, links, results."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status
from fastapi.responses import FileResponse

from app.api.authorization import AuthContext, authorize, hr
from app.api.deps import (
    get_audio_storage,
    get_candidate_link_service,
    get_hr_review_service,
    get_hr_scoring_service,
    get_hr_transcript_service,
    get_result_publishing_service,
    get_scoring_job_service,
)
from app.schemas.hr import (
    AnswerDetailOut,
    CandidateEntryOut,
    IssuedLinkOut,
    JobEntryOut,
    JobPageOut,
    PublishRequest,
    ResultSummaryOut,
    RoleOut,
    ScoreRequest,
    TranscriptRequest,
    TreeRoleOut,
)
from app.models.enums import JobStatus
from app.schemas.types import NoNul
from app.services.audio_storage import AudioStorage
from app.services.candidate_links import CandidateLinkService
from app.services.hr_results import ResultPublishingService
from app.services.hr_review import HrReviewService, TreeFilter
from app.services.hr_scoring import HrScoringService
from app.services.hr_transcripts import HrTranscriptService
from app.services.scoring_jobs import MAX_PAGE_SIZE, ScoringJobService

router = APIRouter(prefix="/hr", tags=["hr"])

Id = Annotated[str, Path(min_length=1, max_length=100), NoNul]
OptionalText = Annotated[str | None, Query(max_length=100), NoNul]
Review = Annotated[HrReviewService, Depends(get_hr_review_service)]
Results = Annotated[ResultPublishingService, Depends(get_result_publishing_service)]
Links = Annotated[CandidateLinkService, Depends(get_candidate_link_service)]
Jobs = Annotated[ScoringJobService, Depends(get_scoring_job_service)]


# Authorization policies (Chain of Responsibility), one per permission.action used below.
AnswersRead = Annotated[AuthContext, Depends(authorize(hr(("answers", "read"))))]
AnswersWrite = Annotated[AuthContext, Depends(authorize(hr(("answers", "write"))))]
ScoresCreate = Annotated[AuthContext, Depends(authorize(hr(("scores", "create"))))]
ScoringJobsRead = Annotated[AuthContext, Depends(authorize(hr(("scoring_jobs", "read"))))]
ScoringJobsWrite = Annotated[AuthContext, Depends(authorize(hr(("scoring_jobs", "write"))))]
CandidatesRead = Annotated[AuthContext, Depends(authorize(hr(("candidates", "read"))))]
CandidatesWrite = Annotated[AuthContext, Depends(authorize(hr(("candidates", "write"))))]
ResultsRead = Annotated[AuthContext, Depends(authorize(hr(("results", "read"))))]
ResultsCreate = Annotated[AuthContext, Depends(authorize(hr(("results", "create"))))]


@router.get("/roles", response_model=list[RoleOut])
async def list_roles(_: AnswersRead, service: Review) -> list[RoleOut]:
    return [RoleOut(role_id=r.id, role_name=r.role_name) for r in await service.roles()]


@router.get("/answers/tree", response_model=list[TreeRoleOut])
async def answer_tree(_: AnswersRead, service: Review,
                      role: OptionalText = None, q: OptionalText = None,
                      unscored: Annotated[bool, Query()] = False) -> list[TreeRoleOut]:
    tree = await service.tree(TreeFilter(role_id=role or None, search=q or None, unscored_only=unscored))
    return [TreeRoleOut.of(r) for r in tree]


@router.get("/answers/{answer_id}", response_model=AnswerDetailOut)
async def answer_detail(answer_id: Id, _: AnswersRead, service: Review) -> AnswerDetailOut:
    return AnswerDetailOut.of(await service.detail(answer_id))


@router.get("/answers/{answer_id}/audio", response_class=FileResponse)
async def answer_audio(answer_id: Id, _: AnswersRead, service: Review,
                       storage: Annotated[AudioStorage, Depends(get_audio_storage)]) -> FileResponse:
    answer = await service.get_answer(answer_id)
    path = storage.path_for(answer.audio_path or "")
    return FileResponse(path, filename=path.name, media_type="application/octet-stream")


@router.put("/answers/{answer_id}/transcript", response_model=AnswerDetailOut)
async def save_transcript(answer_id: Id, body: TranscriptRequest, auth: AnswersWrite,
                          transcripts: Annotated[HrTranscriptService, Depends(get_hr_transcript_service)],
                          service: Review) -> AnswerDetailOut:
    await transcripts.save(auth.current_user, answer_id, body.transcript)
    return AnswerDetailOut.of(await service.detail(answer_id))


@router.post("/answers/{answer_id}/scores", response_model=AnswerDetailOut, status_code=status.HTTP_201_CREATED)
async def score_answer(answer_id: Id, body: ScoreRequest, auth: ScoresCreate,
                       scoring: Annotated[HrScoringService, Depends(get_hr_scoring_service)],
                       service: Review) -> AnswerDetailOut:
    await scoring.score(auth.current_user, answer_id, body.score, body.reason)
    return AnswerDetailOut.of(await service.detail(answer_id))


@router.get("/jobs", response_model=JobPageOut)
async def list_jobs(_: ScoringJobsRead, service: Jobs,
                    status_filter: Annotated[JobStatus | None, Query(alias="status")] = None,
                    page: Annotated[int, Query(ge=1)] = 1,
                    page_size: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = 10) -> JobPageOut:
    return JobPageOut.of(await service.list(status_filter, page, page_size))


@router.post("/jobs/{job_id}/retry", response_model=JobEntryOut)
async def retry_job(job_id: Id, _: ScoringJobsWrite, service: Jobs) -> JobEntryOut:
    return JobEntryOut.of(await service.retry(job_id))


@router.get("/candidates", response_model=list[CandidateEntryOut])
async def search_candidates(_: CandidatesRead, service: Links,
                            q: OptionalText = None) -> list[CandidateEntryOut]:
    return [CandidateEntryOut.of(e) for e in await service.search(q)]


@router.post("/candidates/{candidate_id}/link", response_model=IssuedLinkOut, status_code=status.HTTP_201_CREATED)
async def issue_link(candidate_id: Id, _: CandidatesWrite, service: Links) -> IssuedLinkOut:
    return IssuedLinkOut.of(await service.issue_link(candidate_id))


@router.get("/candidates/{candidate_id}/result", response_model=ResultSummaryOut)
async def result_summary(candidate_id: Id, _: ResultsRead, service: Results,
                         role: Annotated[str, Query(min_length=1, max_length=100), NoNul]) -> ResultSummaryOut:
    return ResultSummaryOut.of(await service.summary(candidate_id, role))


@router.post("/candidates/{candidate_id}/result", response_model=ResultSummaryOut)
async def publish_result(candidate_id: Id, body: PublishRequest, auth: ResultsCreate,
                         service: Results) -> ResultSummaryOut:
    summary = await service.publish(auth.current_user, candidate_id, body.role_id, body.outcome, body.reason)
    return ResultSummaryOut.of(summary)
