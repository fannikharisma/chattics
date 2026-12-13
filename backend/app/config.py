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
)
_TRUE = {"true", "1", "yes", "on"}
_FALSE = {"false", "0", "no", "off"}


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

    @field_validator(*_AI_POSITIVE_WHOLE_NUMBERS, mode="before")
    @classmethod
    def _positive_whole_number(cls, value: Any, info: ValidationInfo) -> int:
        name = info.field_name.upper()
        number = value
        if isinstance(number, str):
            try:
                number = int(number.strip())
            except ValueError:
                pass
        if isinstance(number, bool) or not isinstance(number, int) or number < 1:
            raise ValueError(
                f"{name} must be a positive whole number; got {value!r}."
            )
        return number

    @field_validator("ai_num_retries", mode="before")
    @classmethod
    def _non_negative_whole_number(cls, value: Any) -> int:
        # Retries default to 0, so 0 is valid here; the token and timeout
        # limits above must be at least 1.
        number = value
        if isinstance(number, str):
            try:
                number = int(number.strip())
            except ValueError:
                pass
        if isinstance(number, bool) or not isinstance(number, int) or number < 0:
            raise ValueError(
                f"AI_NUM_RETRIES must be zero or a positive whole number; "
                f"got {value!r}."
            )
        return number

    @field_validator("ai_json_mode", mode="before")
    @classmethod
    def _boolean(cls, value: Any) -> bool:
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        if text in _TRUE:
            return True
        if text in _FALSE:
            return False
        raise ValueError(f"AI_JSON_MODE must be true or false; got {value!r}.")


@lru_cache
def get_settings() -> Settings:
    return Settings()
