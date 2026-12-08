"""The briefing — pure checks. No HTTP, no database, no model."""

import json
from datetime import date
from uuid import UUID

import pytest

from app.briefing import (
    BriefingSettings,
    ConversationBrief,
    KpiBrief,
    SemanticColumn,
    SemanticJoin,
    SemanticLayer,
    SemanticTable,
    TenantContext,
    build_briefing,
    default_period_for_question,
    grain_for,
    kpi_default_period_days,
    kpi_sentences,
)
from app.connectors.fake import FakeConnector

_TODAY = date(2026, 12, 5)
_TENANT = TenantContext(id=UUID("00000000-0000-0000-0000-000000000001"), maximum_period_days=730)
_SETTINGS = BriefingSettings(today=_TODAY)

_BRIEFING_KEYS = {
    "today",
    "dialect",
    "maximum_period_days",
    "default_period_days",
    "tables",
    "kpis",
    "previous_result",
    "question",
}
_TABLE_KEYS = {"name", "meaning", "grain", "columns", "joins"}


def _semantic() -> SemanticLayer:
    return SemanticLayer(
        tables=(
            SemanticTable(
                name="fact_monthly_po",
                meaning="One purchase order line per month.",
                grain="one row per vendor per month",
                columns=(
                    SemanticColumn("vendor_id", "The vendor"),
                    SemanticColumn("po_units", "Units ordered"),
                ),
                joins=(SemanticJoin(("vendor_id",), "dim_vendor", ("vendor_id",)),),
            ),
        )
    )


def _kpi(**overrides) -> KpiBrief:
    fields = {
        "name": "Forecast accuracy (SMAPE)",
        "grain": "month",
        "time_column": "month",
        "formula": "100 minus SMAPE of forecast units against actual units",
        "unit": "%",
        "inputs": ("forecast_units = fact_monthly_forecast.forecast_units",),
        "rules": ("Ignore months with no actual units.",),
    }
    return KpiBrief(**{**fields, **overrides})


def _brief(**kwargs):
    arguments = {
        "tenant_context": _TENANT,
        "conversation": None,
        "question": "which vendors delivered late?",
        "data_source": FakeConnector(),
        "semantic": _semantic(),
        "kpis": [_kpi()],
        "settings": _SETTINGS,
    }
    return build_briefing(**{**arguments, **kwargs})


def test_briefing_carries_only_the_agreed_keys():
    briefing = _brief()

    assert set(briefing) == _BRIEFING_KEYS
    assert set(briefing["tables"][0]) == _TABLE_KEYS
    assert set(briefing["tables"][0]["columns"][0]) == {"name", "meaning"}
    assert '"rows"' not in json.dumps(briefing)


def test_briefing_describes_tables_and_the_question():
    briefing = _brief()

    assert briefing["question"] == "which vendors delivered late?"
    assert briefing["dialect"] == "bigquery"
    assert briefing["today"] == "2026-12-05"
    assert briefing["maximum_period_days"] == 730
    assert briefing["tables"][0]["grain"] == "one row per vendor per month"
    assert briefing["tables"][0]["joins"][0]["to_table"] == "dim_vendor"


def test_empty_semantic_layer_and_kpis_are_empty_lists():
    briefing = _brief(semantic=SemanticLayer(), kpis=[])

    assert briefing["tables"] == []
    assert briefing["kpis"] == []


@pytest.mark.parametrize(
    ("question", "grain"),
    [
        ("forecast accuracy by month", "monthly"),
        ("late deliveries per day", "daily"),
        ("revenue this week", "weekly"),
        ("annual revenue", "yearly"),
        ("which vendors delivered late?", "monthly"),
        ("what happened today?", "monthly"),
    ],
)
def test_grain_comes_from_the_question(question, grain):
    assert grain_for(question) == grain


@pytest.mark.parametrize(
    ("question", "days"),
    [
        ("which vendors delivered late?", 365),
        ("late deliveries per day", 90),
        ("revenue this week", 91),
        ("annual revenue", 730),  # 1825 clamped to the 730 maximum
    ],
)
def test_default_period_is_clamped_to_the_maximum(question, days):
    assert default_period_for_question(question, 730) == days


def test_kpi_default_period_prefers_its_own_then_its_grain():
    assert kpi_default_period_days(_kpi(), 730) == 365
    assert kpi_default_period_days(_kpi(grain="daily"), 730) == 90
    assert kpi_default_period_days(_kpi(default_period_days=1825), 730) == 730


def test_kpi_is_rendered_as_plain_sentences():
    sentences = kpi_sentences(_kpi(), 730)

    assert "Name: Forecast accuracy (SMAPE)" in sentences
    assert "Compare at: Month" in sentences
    assert "Default period: 365 days" in sentences
    assert "Rule: Ignore months with no actual units." in sentences


def test_previous_result_carries_the_question_columns_and_kind():
    briefing = _brief(
        conversation=ConversationBrief(
            previous_question="which vendors delivered late?",
            previous_columns=("vendor_id", "po_units"),
            previous_kind="table",
        )
    )

    assert briefing["previous_result"] == {
        "question": "which vendors delivered late?",
        "columns": ["vendor_id", "po_units"],
        "kind": "table",
        "kpi_name": None,
        "clarification": None,
    }


def test_no_previous_result_on_a_first_question():
    assert _brief(conversation=ConversationBrief())["previous_result"] is None
    assert _brief(conversation=None)["previous_result"] is None

def test_previous_result_can_carry_a_clarification():
    briefing = _brief(
        conversation=ConversationBrief(
            previous_question="which one?",
            previous_kind="clarification",
            previous_clarification="Which vendor do you mean?",
        )
    )

    assert briefing["previous_result"] == {
        "question": "which one?",
        "columns": [],
        "kind": "clarification",
        "kpi_name": None,
        "clarification": "Which vendor do you mean?",
    }
