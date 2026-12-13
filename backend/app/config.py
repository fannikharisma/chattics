"""Application settings from the environment.

The AI runtime limits are read here so an operator can change any of them in
``.env`` without editing code. Each is checked when the process starts, before
any Question can run, and a bad value names the variable it came from.
"""

from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_ENV_FILE = Path(__file__).resolve().parent.parent / ".env"

_AI_POSITIVE_WHOLE_NUMBERS = (
    "ai_answer_max_tokens",
    "ai_timeout_seconds",
    "ai_test_timeout_seconds",
    "ai_chart_max_tokens",
    "ai_layout_max_tokens",
    "ai_retry_max_tokens",
)
_TRUE_FLAGS = {"true"}
_FALSE_FLAGS = {"false"}


def _boolean(value: Any, name: str) -> bool:
    """Parse a true/false environment flag and name the variable on failure."""
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in _TRUE_FLAGS:
        return True
    if text in _FALSE_FLAGS:
        return False
    raise ValueError(f"{name} must be true or false; got {value!r}.")


def _whole_number(value: Any, name: str, minimum: int) -> int:
    """Parse an environment value and reject anything below ``minimum``."""
    number = value
    if isinstance(number, str):
        try:
            number = int(number.strip())
        except ValueError:
            pass
    if isinstance(number, bool) or not isinstance(number, int) or number < minimum:
        floor = "a positive" if minimum else "zero or a positive"
        raise ValueError(f"{name} must be {floor} whole number; got {value!r}.")
    return number


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str
    test_database_url: str
    jwt_secret: str
    encryption_key: str
    test_mode_login: bool = True
    environment: str = "local"

    # AI runtime limits. The defaults suit reasoning models: a reasoning model
    # spends most of its output budget thinking, so a small budget returns no
    # answer text.
    ai_answer_max_tokens: int = 8192
    ai_timeout_seconds: int = 120
    ai_test_timeout_seconds: int = 20
    ai_chart_max_tokens: int = 2048
    ai_layout_max_tokens: int = 4096
    ai_json_mode: bool = True
    ai_num_retries: int = 0
    # One retry with more room, and JSON mode off by default, when a reasoning
    # model returns no answer text because it hit its output-token cap.
    ai_retry_max_tokens: int = 16384
    ai_retry_json_mode: bool = False

    @field_validator(*_AI_POSITIVE_WHOLE_NUMBERS, mode="before")
    @classmethod
    def _positive_whole_number(cls, value: Any, info: ValidationInfo) -> int:
        return _whole_number(value, info.field_name.upper(), minimum=1)

    @field_validator("ai_num_retries", mode="before")
    @classmethod
    def _non_negative_whole_number(cls, value: Any, info: ValidationInfo) -> int:
        # Retries default to 0, so 0 is valid here; the token and timeout
        # limits above must be at least 1.
        return _whole_number(value, info.field_name.upper(), minimum=0)

    @field_validator("ai_json_mode", "ai_retry_json_mode", mode="before")
    @classmethod
    def _boolean_flag(cls, value: Any, info: ValidationInfo) -> bool:
        return _boolean(value, info.field_name.upper())


@lru_cache
def get_settings() -> Settings:
    return Settings()
