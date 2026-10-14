"""Claude client for scoring one answer: structured output, server-side checks, one re-ask.

Errors are sorted for the job runner: TransientScorerError (retry later) or ScorerError (the job
fails). The scorer never invents a score; it returns a checked one or raises.
"""

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

import anthropic
from anthropic.types.beta import BetaMessage
from pydantic import ValidationError

from app.core.config import Settings
from app.scorer import checks
from app.scorer.prompt import system_prompt, user_message
from app.scorer.schema import ScoreOutput

logger = logging.getLogger(__name__)

# Refusals are re-run server-side on Anthropic's recommended fallback model for that category.
# Haiku has no server-side fallback, so the parameter is only sent to other models.
FALLBACK_BETA = "server-side-fallback-2026-07-01"
NO_FALLBACK_PREFIXES = ("claude-haiku",)
OUTPUT_SCHEMA = anthropic.transform_schema(ScoreOutput.model_json_schema())
TRANSIENT_STATUS = {408, 409, 429}


class ScorerError(Exception):
    """The answer cannot be scored by the model; the job fails with this message."""


class TransientScorerError(ScorerError):
    """Temporary API problem (rate limit, overload, network); worth retrying later."""

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


@dataclass(frozen=True)
class ScoringRequest:
    question: str
    rubric: Mapping[str, Any]
    transcript: str


@dataclass(frozen=True)
class ScoreResult:
    output: ScoreOutput
    injection_suspected: bool  # the model's flag OR the server-side phrase check
    model: str  # the model that produced the score (a fallback model if one took over)
    raw: dict[str, Any]


class Scorer(Protocol):
    async def score(self, request: ScoringRequest) -> ScoreResult: ...


def _retry_after(exc: anthropic.APIStatusError) -> float | None:
    try:
        return float(exc.response.headers.get("retry-after", ""))
    except ValueError:
        return None


class ClaudeScorer:
    def __init__(self, client: anthropic.AsyncAnthropic, settings: Settings) -> None:
        self.client = client
        self.settings = settings

    async def score(self, request: ScoringRequest) -> ScoreResult:
        feedback: str | None = None
        for _ in range(2):  # the first try, then one re-ask that says what was wrong
            message = await self._call(request, feedback)
            output, feedback = self._read(message, request.transcript)
            if output is not None:
                injection = output.injection_suspected or checks.injection_markers(request.transcript)
                return ScoreResult(output, injection, message.model, message.to_dict())
            logger.warning("Scorer output rejected request_id=%s: %s", message._request_id, feedback)
        raise ScorerError(f"The model's reply failed the checks twice: {feedback}")

    async def _call(self, request: ScoringRequest, feedback: str | None) -> BetaMessage:
        try:
            return await self.client.beta.messages.create(
                model=self.settings.scorer_model,
                max_tokens=self.settings.scorer_max_tokens,
                **self._fallback_options(),
                thinking={"type": "adaptive"},
                output_config={"effort": self.settings.scorer_effort,
                               "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}},
                system=system_prompt(request.question, request.rubric),
                messages=[{"role": "user", "content": user_message(request.transcript, feedback)}],
            )
        except anthropic.RateLimitError as exc:
            raise TransientScorerError("Rate limited by the Claude API", _retry_after(exc)) from exc
        except anthropic.APIStatusError as exc:
            if exc.status_code >= 500 or exc.status_code in TRANSIENT_STATUS:
                raise TransientScorerError(f"Claude API error {exc.status_code}", _retry_after(exc)) from exc
            raise ScorerError(f"The Claude API rejected the request ({exc.status_code}): {exc.message}"[:500]) from exc
        except anthropic.APIConnectionError as exc:  # includes timeouts
            raise TransientScorerError("Could not reach the Claude API") from exc
        except anthropic.CredentialsError as exc:
            raise ScorerError("No Anthropic credentials are configured for the scorer") from exc

    def _fallback_options(self) -> dict[str, Any]:
        if self.settings.scorer_model.startswith(NO_FALLBACK_PREFIXES):
            return {}
        return {"betas": [FALLBACK_BETA], "fallbacks": "default"}

    @staticmethod
    def _read(message: BetaMessage, transcript: str) -> tuple[ScoreOutput | None, str | None]:
        """(checked output, None) or (None, what was wrong). A refusal fails the job at once."""
        if message.stop_reason == "refusal":
            category = message.stop_details.category if message.stop_details else None
            raise ScorerError(f"The model declined to score this answer (category: {category})")
        if message.stop_reason == "max_tokens":
            return None, "the reply was cut off before it finished"
        text = next((block.text for block in message.content if block.type == "text"), "")
        try:
            output = ScoreOutput.model_validate_json(text)
        except ValidationError:
            return None, "the reply did not match the required format"
        issues = checks.problems(output, transcript)
        return (None, "; ".join(issues)) if issues else (output, None)
