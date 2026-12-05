import pytest

from app.ai import AIAnswer, FakeAI, ModelTarget, parse_answer_json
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


def test_ai_contract_requires_fields_for_its_kind() -> None:
    with pytest.raises(AppError):
        parse_answer_json('{"kind":"answer","query_text":"select 1"}')