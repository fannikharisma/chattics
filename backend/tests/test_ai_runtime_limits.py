"""AI runtime limits are read from the environment and validated (ticket 35).

A pure settings test: no HTTP seam and no model. It proves the defaults and
that a bad value stops the process with a message naming the variable.
"""

import pytest
from pydantic import ValidationError

from app.config import Settings

_AI_ENV = (
    "AI_ANSWER_MAX_TOKENS",
    "AI_TIMEOUT_SECONDS",
    "AI_TEST_TIMEOUT_SECONDS",
    "AI_CHART_MAX_TOKENS",
    "AI_LAYOUT_MAX_TOKENS",
    "AI_JSON_MODE",
    "AI_NUM_RETRIES",
    "AI_RETRY_MAX_TOKENS",
    "AI_RETRY_JSON_MODE",
)
_BOOLEAN_ENV = ("AI_JSON_MODE", "AI_RETRY_JSON_MODE")
_INTEGER_ENV = tuple(
    name
    for name in _AI_ENV
    if name not in (*_BOOLEAN_ENV, "AI_NUM_RETRIES")
)

_REQUIRED = {
    "database_url": "postgresql+psycopg://app@example.test/app",
    "test_database_url": "postgresql+psycopg://app@example.test/test",
    "jwt_secret": "test-secret",
    "encryption_key": "test-key",
}


@pytest.fixture(autouse=True)
def _clear_ai_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in _AI_ENV:
        monkeypatch.delenv(name, raising=False)


def _settings() -> Settings:
    return Settings(_env_file=None, **_REQUIRED)


def test_ai_limits_default_to_reasoning_model_sizes() -> None:
    settings = _settings()

    assert settings.ai_answer_max_tokens == 8192
    assert settings.ai_timeout_seconds == 120
    assert settings.ai_test_timeout_seconds == 20
    assert settings.ai_chart_max_tokens == 2048
    assert settings.ai_layout_max_tokens == 4096
    assert settings.ai_json_mode is True
    assert settings.ai_num_retries == 0
    assert settings.ai_retry_max_tokens == 16384
    assert settings.ai_retry_json_mode is False


def test_retry_budget_is_larger_than_the_first_answer_budget() -> None:
    settings = _settings()

    assert settings.ai_retry_max_tokens > settings.ai_answer_max_tokens


@pytest.mark.parametrize("name", _INTEGER_ENV)
@pytest.mark.parametrize("value", ["0", "-3", "many"])
def test_bad_whole_number_names_the_variable(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)

    with pytest.raises(ValidationError) as caught:
        _settings()

    assert name in str(caught.value)


@pytest.mark.parametrize("value", ["0", "3"])
def test_retries_may_be_zero(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    # 0 is the documented default, so only negatives and non-numbers fail.
    monkeypatch.setenv("AI_NUM_RETRIES", value)

    assert _settings().ai_num_retries == int(value)


@pytest.mark.parametrize("value", ["-1", "many"])
def test_bad_retry_count_names_the_variable(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("AI_NUM_RETRIES", value)

    with pytest.raises(ValidationError) as caught:
        _settings()

    assert "AI_NUM_RETRIES" in str(caught.value)


@pytest.mark.parametrize("name", _BOOLEAN_ENV)
@pytest.mark.parametrize("value", ["true", "false"])
def test_flags_read_a_boolean(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)

    assert getattr(_settings(), name.lower()) is (value == "true")


@pytest.mark.parametrize("name", _BOOLEAN_ENV)
@pytest.mark.parametrize("value", ["maybe", "2"])
def test_bad_flag_names_the_variable(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)

    with pytest.raises(ValidationError) as caught:
        _settings()

    assert name in str(caught.value)
