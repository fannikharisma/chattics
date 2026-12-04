"""The AI seam: one answering contract and one model connectivity test.

Tests never call a model. They override ``get_ai`` with ``FakeAI`` through
FastAPI's dependency overrides; the fake records the exact messages it would
have sent and can fail with any of the plain error codes.
"""

import logging
import time
from dataclasses import dataclass
from typing import Any, Protocol

from litellm import completion
from litellm.exceptions import (
    APIConnectionError,
    AuthenticationError,
    BadRequestError,
    NotFoundError,
    PermissionDeniedError,
    Timeout,
)

logger = logging.getLogger(__name__)

_MAX_TEST_SECONDS = 20
_HELLO = "hello"
NO_TENANT_DATA_MESSAGE = "No Tenant data was sent — only the word hello."

SUPPORTED_PROVIDERS = ("gemini", "openai", "anthropic", "other")
_PREFIXES = {
    "gemini": "gemini",
    "openai": "openai",
    "anthropic": "anthropic",
    "other": "openai",
}

_CHECK_ORDER = ("reached_provider", "key_accepted", "model_answered")
CHECK_LABELS = {
    "reached_provider": "Reached the provider",
    "key_accepted": "Key accepted",
    "model_answered": "Model answered",
}
_FAILED_CHECK = {
    "provider_unreachable": "reached_provider",
    "key_rejected": "key_accepted",
    "unknown_model": "model_answered",
    "provider_error": "model_answered",
}
_FAILURE_MESSAGES = {
    "unknown_model": "The provider does not recognise that model name.",
    "key_rejected": "The provider rejected the API key.",
    "provider_unreachable": "Could not reach the provider. Check the address.",
    "provider_error": "The provider returned an error. Please try again.",
}


@dataclass(frozen=True)
class AIAnswer:
    """What the AI is allowed to return: a Query, an Assumption, a note, a chart."""

    query_text: str
    assumption: str | None = None
    kpi_note: str | None = None
    chart_suggestion: dict[str, Any] | None = None


@dataclass(frozen=True)
class ModelTarget:
    """The exact settings being tested. The key is plaintext and never stored here."""

    provider: str
    model_name: str
    address: str
    api_key: str


@dataclass(frozen=True)
class TestCheck:
    key: str
    label: str
    passed: bool


@dataclass(frozen=True)
class ModelTestError:
    code: str
    message: str


@dataclass(frozen=True)
class ModelTestResult:
    checklist: list[TestCheck]
    duration_ms: int
    message: str
    error: ModelTestError | None


def litellm_model_id(provider: str, model_name: str) -> str:
    """One provider mapping, reused by the answerer in ticket 07."""
    return f"{_PREFIXES[provider]}/{model_name}"


def _duration_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def _success(duration_ms: int) -> ModelTestResult:
    return ModelTestResult(
        checklist=[
            TestCheck(key=key, label=CHECK_LABELS[key], passed=True)
            for key in _CHECK_ORDER
        ],
        duration_ms=duration_ms,
        message=NO_TENANT_DATA_MESSAGE,
        error=None,
    )


def _failure(code: str, duration_ms: int) -> ModelTestResult:
    failed_at = _CHECK_ORDER.index(_FAILED_CHECK[code])
    message = _FAILURE_MESSAGES[code]
    return ModelTestResult(
        checklist=[
            TestCheck(key=key, label=CHECK_LABELS[key], passed=index < failed_at)
            for index, key in enumerate(_CHECK_ORDER[: failed_at + 1])
        ],
        duration_ms=duration_ms,
        message=message,
        error=ModelTestError(code=code, message=message),
    )


def _mentions_key(text: str) -> bool:
    lowered = text.lower()
    return "api key" in lowered or "api_key" in lowered or "apikey" in lowered


def _failure_code(exc: Exception) -> str:
    if isinstance(exc, (APIConnectionError, Timeout)):
        return "provider_unreachable"
    if isinstance(exc, (AuthenticationError, PermissionDeniedError)):
        return "key_rejected"
    if isinstance(exc, BadRequestError):
        return "key_rejected" if _mentions_key(str(exc)) else "unknown_model"
    if isinstance(exc, NotFoundError):
        return "unknown_model"
    return "provider_error"


class AI(Protocol):
    def answer(self, question: str, briefing: dict[str, Any]) -> AIAnswer: ...

    def test_model(self, target: ModelTarget) -> ModelTestResult: ...


_LATE_DELIVERIES_QUERY = """
select vendor_id, month, po_units, promised_date, delivered_date
from fact_monthly_po
where delivered_date > promised_date
""".strip()


class FakeAI:
    """Canned answers plus a configurable model test. Used by tests and demos."""

    def __init__(self, fail_test_with: str | None = None) -> None:
        self.fail_test_with = fail_test_with
        self.messages: list[str] = []

    def answer(self, question: str, briefing: dict[str, Any]) -> AIAnswer:
        words = question.lower()

        if "late" in words:
            return AIAnswer(
                query_text=_LATE_DELIVERIES_QUERY,
                assumption=(
                    "I treated a delivery as late when it arrived after the "
                    "promised date, across every month in the Data Source."
                ),
                chart_suggestion={
                    "type": "bar",
                    "x": "vendor_id",
                    "y": "po_units",
                },
            )

        return AIAnswer(
            query_text="select * from dim_vendor",
            assumption="I assumed you want the full list of vendors.",
        )

    def test_model(self, target: ModelTarget) -> ModelTestResult:
        self.messages.append(_HELLO)
        if self.fail_test_with is not None:
            return _failure(self.fail_test_with, duration_ms=1)
        return _success(duration_ms=1)


class LiteLLMAnswerer:
    """The real model test now; the answering half arrives in ticket 07."""

    def answer(self, question: str, briefing: dict[str, Any]) -> AIAnswer:
        raise NotImplementedError("The answering path arrives in ticket 07.")

    def test_model(self, target: ModelTarget) -> ModelTestResult:
        started = time.perf_counter()
        try:
            completion(
                model=litellm_model_id(target.provider, target.model_name),
                messages=[{"role": "user", "content": _HELLO}],
                api_key=target.api_key,
                api_base=target.address or None,
                timeout=_MAX_TEST_SECONDS,
            )
        except Exception as exc:
            code = _failure_code(exc)
            logger.warning("model test failed: %s", code)
            return _failure(code, _duration_ms(started))
        return _success(_duration_ms(started))


def get_ai() -> AI:
    """FastAPI dependency. Tests override this with the fake; nothing else supplies an AI."""
    return LiteLLMAnswerer()