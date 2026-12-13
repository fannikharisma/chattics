from types import SimpleNamespace

import pytest

from app.ai import (
    AIAnswer,
    FakeAI,
    ModelTarget,
    _hit_token_cap,
    parse_answer_json,
)
from app.connectors.base import ResultSet
from app.connectors.fake import FakeConnector
from app.errors import AppError

_TARGET = ModelTarget(
    provider="other",
    model_name="fake-model",
    address="",
    api_key="test-key",
)


def test_fake_ai_returns_canned_answer(fake_ai: FakeAI) -> None:
    answer = fake_ai.answer(
        {"question": "which vendors delivered late?"}, _TARGET
    )

    assert isinstance(answer, AIAnswer)
    assert answer.kind == "answer"
    assert answer.query_text and answer.query_text.strip()
    assert answer.assumption and answer.assumption.strip()
    assert answer.chart_suggestion is not None
    assert answer.chart_suggestion.type == "bar"


def test_ai_contract_parses_a_canned_answer() -> None:
    answer = parse_answer_json(
        '{"kind":"answer","query_text":"select 1","assumption":"Counted all rows."}'
    )

    assert answer.kind == "answer"
    assert answer.query_text == "select 1"
    assert answer.assumption == "Counted all rows."


def test_ai_contract_rejects_malformed_json() -> None:
    with pytest.raises(AppError) as caught:
        parse_answer_json("not json")

    assert caught.value.code == "ai_malformed"
    assert caught.value.status == 422


def test_ai_contract_parses_json_wrapped_in_prose() -> None:
    answer = parse_answer_json(
        "Here is the JSON:\n"
        '{"kind":"answer","query_text":"select 1","assumption":"Counted all rows."}\n'
        "Hope that helps."
    )

    assert answer.kind == "answer"
    assert answer.query_text == "select 1"


def test_ai_contract_parses_json_inside_a_fence_with_prose() -> None:
    answer = parse_answer_json(
        "Sure, here you go:\n"
        "```json\n"
        '{"kind":"answer","query_text":"select 1","assumption":"Counted all rows."}\n'
        "```\n"
        "Let me know."
    )

    assert answer.kind == "answer"
    assert answer.query_text == "select 1"


def test_ai_contract_keeps_braces_inside_strings() -> None:
    answer = parse_answer_json(
        'Result: {"kind":"answer","query_text":"select \'{x}\' as brace",'
        '"assumption":"a {b} c"}'
    )

    assert answer.query_text == "select '{x}' as brace"
    assert answer.assumption == "a {b} c"


def test_ai_contract_skips_a_brace_in_the_prose() -> None:
    answer = parse_answer_json(
        "Use {this} format: "
        '{"kind":"answer","query_text":"select 1","assumption":"ok"}'
    )

    assert answer.query_text == "select 1"


def _reply(content: object, finish_reason: str | None) -> object:
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=content), finish_reason=finish_reason
            )
        ]
    )


@pytest.mark.parametrize("content", [None, "", "   "])
def test_retry_rule_catches_an_empty_token_capped_reply(content: object) -> None:
    assert _hit_token_cap(_reply(content, "length")) is True


@pytest.mark.parametrize(
    ("content", "finish_reason"),
    [
        ('{"kind":"answer"}', "length"),
        (None, "stop"),
        ("", None),
    ],
)
def test_retry_rule_ignores_other_replies(
    content: object, finish_reason: str | None
) -> None:
    assert _hit_token_cap(_reply(content, finish_reason)) is False


@pytest.mark.parametrize("reply", [None, SimpleNamespace(choices=[])])
def test_retry_rule_ignores_a_malformed_response(reply: object) -> None:
    assert _hit_token_cap(reply) is False


def test_ai_contract_requires_fields_for_its_kind() -> None:
    with pytest.raises(AppError):
        parse_answer_json('{"kind":"answer","query_text":"select 1"}')