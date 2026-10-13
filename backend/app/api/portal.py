"""Candidate portal endpoints: roles, sessions, questions, answers, results."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Header, Path, Query, Response, UploadFile, status

from app.api.authorization import AuthContext, authorize, candidate
from app.api.deps import get_answer_service, get_interview_service, get_result_service
from app.models.enums import AnswerType
from app.schemas.portal import AnswerOut, QuestionOut, ResultOut, SessionOut, StartSessionRequest
from app.schemas.types import NoNul
from app.services.answers import AnswerSubmissionService, SubmitAnswerCommand
from app.services.interview import InterviewService
from app.services.results import CandidateResultService

router = APIRouter(prefix="/portal", tags=["portal"])

Candidate = Annotated[AuthContext, Depends(authorize(candidate()))]
Interview = Annotated[InterviewService, Depends(get_interview_service)]
RoleId = Annotated[str, Query(alias="role", min_length=1, max_length=100), NoNul]
RolePath = Annotated[str, Path(min_length=1, max_length=100), NoNul]


@router.get("/roles", response_model=list[SessionOut])
async def list_roles(auth: Candidate, service: Interview) -> list[SessionOut]:
    return [SessionOut.of(view) for view in await service.list_roles(auth.current_candidate)]


@router.post("/sessions", response_model=SessionOut)
async def start_session(body: StartSessionRequest, auth: Candidate, service: Interview) -> SessionOut:
    return SessionOut.of(await service.start_session(auth.current_candidate, body.role_id))


@router.get("/questions", response_model=QuestionOut)
async def get_question(auth: Candidate, service: Interview, role_id: RoleId,
                       index: Annotated[int, Query(ge=1, le=1000)]) -> QuestionOut:
    return QuestionOut.of(await service.get_question(auth.current_candidate, role_id, index))


@router.post("/answers", response_model=AnswerOut, status_code=status.HTTP_201_CREATED)
async def submit_answer(
    response: Response,
    auth: Candidate,
    service: Annotated[AnswerSubmissionService, Depends(get_answer_service)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=100), NoNul],
    role_id: Annotated[str, Form(min_length=1, max_length=100), NoNul],
    question_id: Annotated[str, Form(min_length=1, max_length=100), NoNul],
    answer_type: Annotated[AnswerType, Form()],
    text: Annotated[str | None, Form(), NoNul] = None,
    audio: Annotated[UploadFile | None, File()] = None,
) -> AnswerOut:
    command = SubmitAnswerCommand(role_id=role_id, question_id=question_id, answer_type=answer_type,
                                  idempotency_key=idempotency_key, text=text, audio=audio)
    result = await service.submit(auth.current_candidate, command)
    if not result.created:
        response.status_code = status.HTTP_200_OK
    return AnswerOut.of(result.answer)


@router.post("/sessions/{role_id}/submit", response_model=SessionOut)
async def finish_session(role_id: RolePath, auth: Candidate, service: Interview) -> SessionOut:
    return SessionOut.of(await service.finish_session(auth.current_candidate, role_id))


@router.get("/results", response_model=ResultOut)
async def get_result(auth: Candidate, service: Annotated[CandidateResultService, Depends(get_result_service)],
                     role_id: RoleId) -> ResultOut:
    return ResultOut.of(await service.get(auth.current_candidate, role_id))
