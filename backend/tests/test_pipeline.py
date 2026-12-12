"""The Question pipeline through the HTTP seam.

Every test asks through ``POST /api/conversations/{id}/messages`` and asserts on
the response and on database state. The fake AI and fake connector supply the
model and warehouse edges; nothing reaches a real provider or BigQuery.
"""

import json
from datetime import date, timedelta

import pytest
from sqlalchemy import text

from app.connectors import SUPPORTED_ENGINE, get_connector_factory
from app.connectors.fake import FakeConnector
from app.errors import AppError
from app.main import app
from tests.conftest import auth, make_tenant, seed_pipeline, signin_as

_LATE = "which vendors delivered late?"
_PLANT_STRUCTURE = {
    "tables": [{"name": "plant_master", "columns": ["plant_id", "plant_name"]}]
}
_KPI = {
    "name": "Forecast accuracy (SMAPE)",
    "grain": "monthly",
    "time_column": "month",
    "formula": "100 minus SMAPE of forecast units against actual units",
    "unit": "%",
    "default_period_days": 365,
}


def _ask(client, token, conversation, question):
    return client.post(
        f"/api/conversations/{conversation}/messages",
        json={"question": question},
        headers=auth(token),
    )


def _answer(client, token, conversation, question):
    response = _ask(client, token, conversation, question)
    assert response.status_code == 200, response.text
    return response.json()


def _use_connector(connector):
    """Swap the connector for one test, keeping the factory's engine check."""

    def factory(fields):
        if fields.get("engine", "").strip() != SUPPORTED_ENGINE:
            raise AppError("unknown_engine", "This engine is not available yet.", 400)
        return connector

    app.dependency_overrides[get_connector_factory] = lambda: factory


def _insert_kpi(db, tenant_id, **overrides) -> None:
    db.execute(
        text(
            """
            insert into kpis
                (tenant_id, name, grain, time_column, formula, unit,
                 default_period_days)
            values
                (:tenant_id, :name, :grain, :time_column, :formula, :unit,
                 :default_period_days)
            """
        ),
        {"tenant_id": tenant_id, **{**_KPI, **overrides}},
    )
    db.commit()


def _messages(db, conversation_id):
    return db.execute(
        text(
            "select role, kind, content, query_log_id from messages "
            "where conversation_id = :id order by created_at, id"
        ),
        {"id": conversation_id},
    ).mappings().all()


def _logs(db, conversation_id):
    return db.execute(
        text("select * from query_log where conversation_id = :id"),
        {"id": conversation_id},
    ).mappings().all()


def _answer_json(query: str, assumption: str = "I assumed the obvious.") -> str:
    return json.dumps(
        {"kind": "answer", "query_text": query, "assumption": assumption}
    )


# 1. The happy path


def test_question_produces_a_result_table_and_two_messages(client, db, settings):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)

    answer = _answer(client, token, seeded.conversation.id, _LATE)

    assert answer["kind"] == "answer"
    assert answer["assumption"]
    assert answer["row_count"] == 9
    assert answer["columns"] == [
        "vendor_id",
        "month",
        "po_units",
        "promised_date",
        "delivered_date",
    ]
    messages = _messages(db, seeded.conversation.id)
    assert [message["role"] for message in messages] == ["user", "assistant"]
    assert messages[0]["content"]["text"] == _LATE
    assert messages[1]["kind"] == "assumption"


def test_every_answer_writes_one_query_log_row(client, db, settings):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)

    _answer(client, token, seeded.conversation.id, _LATE)

    logs = _logs(db, seeded.conversation.id)
    assert len(logs) == 1
    log = logs[0]
    assert log["question"] == _LATE
    assert "fact_monthly_po" in log["query_text"]
    assert "{{period_start}}" not in log["query_text"]
    assert "{{period_start}}" in log["query_template"]
    assert log["verdict"] == "no_answer"
    assert log["result"] == "succeeded"
    assert log["row_count"] == 9
    assert log["period_days"] == 90
    assert log["trimmed"] is False
    assert set(log["checks"]) == {
        "read_only",
        "allowed_tables",
        "maximum_period",
        "row_limit",
    }


def test_answer_never_contains_the_query(client, db, settings):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)

    answer = _answer(client, token, seeded.conversation.id, _LATE)

    rendered = json.dumps(answer).lower()
    assert "select " not in rendered
    assert "{{period_start}}" not in rendered


# 2. Clarification and KPI


def test_clarification_writes_a_message_and_no_query_log(client, db, settings):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)

    answer = _answer(client, token, seeded.conversation.id, "unclear which one?")

    assert answer["kind"] == "clarification"
    assert answer["clarification"]
    assert _logs(db, seeded.conversation.id) == []
    assert [message["kind"] for message in _messages(db, seeded.conversation.id)] == [
        "question",
        "clarification",
    ]


def test_kpi_answer_stores_a_note_and_matches_the_kpi(client, db, settings):
    seeded = seed_pipeline(db, settings)
    _insert_kpi(db, seeded.tenant.id)
    token = signin_as(db, client, seeded.user.id)

    answer = _answer(
        client, token, seeded.conversation.id, "forecast accuracy for the last year"
    )

    assert answer["kind"] == "kpi"
    assert answer["kpi_name"] == "Forecast accuracy (SMAPE)"
    assert answer["assumption"] is None
    log = _logs(db, seeded.conversation.id)[0]
    assert log["verdict"] == "kpi_matched"
    assert log["kpi_id"] is not None
    assert log["period_days"] == 365
    assert _messages(db, seeded.conversation.id)[-1]["kind"] == "kpi_note"


# 3. The AI is not trusted


def test_malformed_ai_json_is_a_plain_failure(client, db, settings, fake_ai):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)
    fake_ai.raw_answer = "{not json"

    response = _ask(client, token, seeded.conversation.id, _LATE)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "ai_malformed"
    log = _logs(db, seeded.conversation.id)[0]
    assert log["result"] == "failed"
    assert log["query_text"] is None


def test_a_prose_wrapped_ai_reply_still_answers(client, db, settings, fake_ai):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)
    fake_ai.raw_answer = (
        "Here is the answer:\n"
        + _answer_json("select * from dim_vendor")
        + "\nLet me know if that helps."
    )

    answer = _answer(client, token, seeded.conversation.id, _LATE)

    assert answer["kind"] == "answer"
    log = _logs(db, seeded.conversation.id)[0]
    assert log["result"] == "succeeded"
    assert "dim_vendor" in log["query_text"]


@pytest.mark.parametrize(
    ("query", "code"),
    [
        ("delete from fact_monthly_po", "query_not_read_only"),
        ("update dim_vendor set country = 'X'", "query_not_read_only"),
        ("insert into dim_vendor select 1", "query_not_read_only"),
        ("create table stolen as select * from dim_vendor", "query_not_read_only"),
        ("select * into other from dim_vendor", "query_not_read_only"),
        ("show tables", "query_not_read_only"),
        ("select * from payroll_secrets", "table_not_allowed"),
        ("select 1; select 2", "query_multiple_statements"),
        ("select from where", "query_invalid"),
    ],
)
def test_untrusted_query_is_refused_and_never_runs(
    client, db, settings, fake_ai, query, code
):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)
    fake_ai.raw_answer = _answer_json(query)

    response = _ask(client, token, seeded.conversation.id, _LATE)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == code
    assert _logs(db, seeded.conversation.id)[0]["result"] == "failed"


def test_unknown_table_is_named_in_the_message(client, db, settings, fake_ai):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)
    fake_ai.raw_answer = _answer_json("select * from payroll_secrets")

    response = _ask(client, token, seeded.conversation.id, _LATE)

    assert "payroll_secrets" in response.json()["error"]["message"]


def test_row_cap_reaches_the_connector(client, db, settings, fake_ai, fake_connector):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)
    fake_ai.raw_answer = _answer_json("select * from dim_vendor")

    _answer(client, token, seeded.conversation.id, _LATE)

    assert fake_connector.runs[0] == "SELECT * FROM dim_vendor LIMIT 10000"


def test_bigger_existing_limit_is_lowered_to_the_cap(
    client, db, settings, fake_ai, fake_connector
):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)
    fake_ai.raw_answer = _answer_json("select * from dim_vendor limit 999999")

    _answer(client, token, seeded.conversation.id, _LATE)

    assert fake_connector.runs[0] == "SELECT * FROM dim_vendor LIMIT 10000"


def test_smaller_existing_limit_is_kept(
    client, db, settings, fake_ai, fake_connector
):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)
    fake_ai.raw_answer = _answer_json("select * from dim_vendor limit 5")

    _answer(client, token, seeded.conversation.id, _LATE)

    assert fake_connector.runs[0] == "SELECT * FROM dim_vendor LIMIT 5"
    checks = _logs(db, seeded.conversation.id)[0]["checks"]
    assert checks["row_limit"] == "At most 5 rows are returned."


def test_checks_carry_the_four_sentences(client, db, settings):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)

    _answer(client, token, seeded.conversation.id, _LATE)

    checks = _logs(db, seeded.conversation.id)[0]["checks"]
    assert set(checks) == {
        "read_only",
        "allowed_tables",
        "maximum_period",
        "row_limit",
    }
    assert all(sentence for sentence in checks.values())
    assert "90 days" in checks["maximum_period"]


def test_cte_alias_is_not_mistaken_for_a_table(
    client, db, settings, fake_ai, fake_connector
):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)
    fake_ai.raw_answer = _answer_json(
        "with recent as (select * from fact_monthly_po) select * from recent"
    )

    _answer(client, token, seeded.conversation.id, _LATE)

    assert fake_connector.runs[0] == (
        "WITH recent AS (SELECT * FROM fact_monthly_po) "
        "SELECT * FROM recent LIMIT 10000"
    )


def test_table_qualified_with_its_own_dataset_is_allowed(
    client, db, settings, fake_ai, fake_connector
):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)
    fake_ai.raw_answer = _answer_json("select * from demo_dataset.fact_monthly_po")

    _answer(client, token, seeded.conversation.id, _LATE)

    assert fake_connector.runs[0] == (
        "SELECT * FROM demo_dataset.fact_monthly_po LIMIT 10000"
    )


@pytest.mark.parametrize(
    "query",
    [
        "select * from payroll.fact_monthly_po",
        "select * from other-project.demo_dataset.fact_monthly_po",
    ],
)
def test_table_outside_the_data_source_is_rejected(
    client, db, settings, fake_ai, query
):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)
    fake_ai.raw_answer = _answer_json(query)

    response = _ask(client, token, seeded.conversation.id, _LATE)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "table_not_allowed"


def test_briefing_carries_structure_not_rows(client, db, settings, fake_ai):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)

    _answer(client, token, seeded.conversation.id, _LATE)

    briefing = fake_ai.answer_calls[0]
    rendered = json.dumps(briefing)
    assert set(briefing) == {
        "today",
        "dialect",
        "maximum_period_days",
        "default_period_days",
        "tables",
        "kpis",
        "previous_result",
        "question",
    }
    assert briefing["question"] == _LATE
    assert briefing["dialect"] == "bigquery"
    assert briefing["today"] == date.today().isoformat()
    assert briefing["maximum_period_days"] == 730
    assert {table["name"] for table in briefing["tables"]} == {
        "dim_vendor",
        "fact_monthly_po",
        "fact_monthly_forecast",
    }
    assert set(briefing["tables"][0]) == {
        "name",
        "meaning",
        "grain",
        "columns",
        "joins",
    }
    assert briefing["kpis"] == []
    assert '"rows"' not in rendered
    assert "Northwind Traders" not in rendered
    assert "Globex" not in rendered


# 4. Periods and trimming


def test_no_period_uses_the_grain_default(client, db, settings, fake_ai):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)
    fake_ai.period_days = None

    _answer(client, token, seeded.conversation.id, _LATE)

    assert fake_ai.answer_calls[0]["default_period_days"] == 365
    assert _logs(db, seeded.conversation.id)[0]["period_days"] == 365


@pytest.mark.parametrize(
    ("question", "days"),
    [
        ("sales by month", 365),
        ("late deliveries per day", 90),
        ("revenue this week", 91),
        ("annual revenue", 730),
        ("which vendors delivered late?", 365),
    ],
)
def test_default_period_comes_from_the_question(
    client, db, settings, fake_ai, question, days
):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)

    _answer(client, token, seeded.conversation.id, question)

    assert fake_ai.answer_calls[0]["default_period_days"] == days


@pytest.mark.parametrize(
    ("grain", "own", "days"),
    [("monthly", None, 365), ("daily", None, 90), ("monthly", 1825, 730)],
)
def test_kpi_default_period_prefers_its_own_then_its_grain(
    client, db, settings, fake_ai, grain, own, days
):
    seeded = seed_pipeline(db, settings)
    _insert_kpi(db, seeded.tenant.id, grain=grain, default_period_days=own)
    token = signin_as(db, client, seeded.user.id)

    _answer(client, token, seeded.conversation.id, "forecast accuracy for the last year")

    assert fake_ai.answer_calls[0]["kpis"][0]["default_period_days"] == days


def test_kpi_is_rendered_as_plain_sentences(client, db, settings, fake_ai):
    seeded = seed_pipeline(db, settings)
    _insert_kpi(db, seeded.tenant.id)
    token = signin_as(db, client, seeded.user.id)

    _answer(client, token, seeded.conversation.id, "forecast accuracy for the last year")

    kpi = fake_ai.answer_calls[0]["kpis"][0]
    assert "Name: Forecast accuracy (SMAPE)" in kpi["sentences"]
    assert "Compare at: Month" in kpi["sentences"]
    assert "Default period: 365 days" in kpi["sentences"]
    assert (
        "The AI sees this text and never rows of data."
        in kpi["ai_reading"]
    )


@pytest.mark.parametrize(
    ("requested", "days", "trimmed"),
    [(0, 1, False), (730, 730, False), (1825, 730, True)],
)
def test_period_is_clamped_to_at_least_one_day_and_at_most_the_maximum(
    client, db, settings, fake_ai, requested, days, trimmed
):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)
    fake_ai.period_days = requested

    answer = _answer(client, token, seeded.conversation.id, _LATE)

    assert answer["trimmed"] is trimmed
    assert _logs(db, seeded.conversation.id)[0]["period_days"] == days


def test_one_placeholder_is_rejected(client, db, settings, fake_ai):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)
    fake_ai.raw_answer = _answer_json(
        "select * from dim_vendor where d >= {{period_start}}"
    )

    response = _ask(client, token, seeded.conversation.id, _LATE)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_period_placeholders"
    assert _logs(db, seeded.conversation.id)[0]["result"] == "failed"


def test_query_without_placeholders_is_untouched(
    client, db, settings, fake_ai, fake_connector
):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)
    fake_ai.raw_answer = _answer_json(
        "select vendor_id, vendor_name, country from dim_vendor"
    )

    _answer(client, token, seeded.conversation.id, _LATE)

    assert fake_connector.runs[0] == (
        "SELECT vendor_id, vendor_name, country FROM dim_vendor LIMIT 10000"
    )


def test_long_question_is_trimmed_with_a_note(client, db, settings, fake_ai):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)
    fake_ai.period_days = 1825

    answer = _answer(client, token, seeded.conversation.id, _LATE)

    today = date.today()
    start = (today - timedelta(days=730)).isoformat()
    assert answer["trimmed"] is True
    assert answer["assumption"].endswith(
        "This Question covers more time than your company allows, so the data "
        "was limited to the last 730 days."
    )
    log = _logs(db, seeded.conversation.id)[0]
    assert log["trimmed"] is True
    assert f"'{start}'" in log["query_text"]
    assert f"'{today.isoformat()}'" in log["query_text"]


def test_changed_maximum_period_trims_the_ask_path(
    client, db, settings, fake_ai, fake_connector
):
    seeded = seed_pipeline(db, settings)
    db.execute(
        text(
            "insert into tenant_settings (tenant_id, maximum_period_days) "
            "values (:tenant, 180)"
        ),
        {"tenant": seeded.tenant.id},
    )
    db.commit()
    token = signin_as(db, client, seeded.user.id)
    fake_ai.period_days = 1825

    answer = _answer(client, token, seeded.conversation.id, _LATE)

    today = date.today()
    start = (today - timedelta(days=180)).isoformat()
    assert answer["trimmed"] is True
    assert "limited to the last 180 days" in answer["assumption"]
    log = _logs(db, seeded.conversation.id)[0]
    assert log["trimmed"] is True
    assert log["period_days"] == 180
    assert f"'{start}'" in log["query_text"]
    assert f"'{today.isoformat()}'" in log["query_text"]
    assert f"'{start}'" in fake_connector.runs[0]
    assert f"'{today.isoformat()}'" in fake_connector.runs[0]


# 5. The one retry


def test_one_transient_failure_retries_once(client, db, settings):
    seeded = seed_pipeline(db, settings)
    connector = FakeConnector(fail_runs=1)
    _use_connector(connector)
    token = signin_as(db, client, seeded.user.id)

    answer = _answer(client, token, seeded.conversation.id, _LATE)

    assert answer["kind"] == "answer"
    assert len(connector.runs) == 2
    log = _logs(db, seeded.conversation.id)[0]
    assert log["result"] == "succeeded_after_retry"
    assert log["retry_note"]


def test_second_failure_is_reported_plainly(client, db, settings):
    seeded = seed_pipeline(db, settings)
    connector = FakeConnector(fail_runs=2)
    _use_connector(connector)
    token = signin_as(db, client, seeded.user.id)

    response = _ask(client, token, seeded.conversation.id, _LATE)

    assert response.status_code == 500
    error = response.json()["error"]
    assert error["code"] == "query_failed"
    assert "select" not in error["message"].lower()
    assert len(connector.runs) == 2
    assert _logs(db, seeded.conversation.id)[0]["result"] == "failed"


# 6. Prerequisites and the conversation thread


def test_asking_without_a_connected_data_source_is_refused(client, db, settings):
    seeded = seed_pipeline(db, settings, connected=False)
    token = signin_as(db, client, seeded.user.id)

    response = _ask(client, token, seeded.conversation.id, _LATE)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "data_source_not_connected"
    assert _messages(db, seeded.conversation.id) == []


def test_asking_without_a_working_model_is_refused(client, db, settings):
    seeded = seed_pipeline(db, settings, model_status="not_set")
    token = signin_as(db, client, seeded.user.id)

    response = _ask(client, token, seeded.conversation.id, _LATE)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "model_not_configured"
    assert _messages(db, seeded.conversation.id) == []


def test_first_question_has_no_previous_result(client, db, settings, fake_ai):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)

    _answer(client, token, seeded.conversation.id, _LATE)

    assert fake_ai.answer_calls[0]["previous_result"] is None


def test_followup_briefing_contains_previous_question_and_columns(
    client, db, settings, fake_ai
):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)

    _answer(client, token, seeded.conversation.id, _LATE)
    _answer(client, token, seeded.conversation.id, "only the top 3")

    previous = fake_ai.answer_calls[1]["previous_result"]
    assert previous["question"] == _LATE
    assert previous["columns"] == [
        "vendor_id",
        "month",
        "po_units",
        "promised_date",
        "delivered_date",
    ]
    assert previous["kind"] == "table"


def test_followup_briefing_contains_no_rows(client, db, settings, fake_ai):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)

    _answer(client, token, seeded.conversation.id, _LATE)
    _answer(client, token, seeded.conversation.id, "only the top 3")

    rendered = json.dumps(fake_ai.answer_calls[1])
    for value in ("Northwind Traders", "Globex GmbH", "2026-07-10"):
        assert value not in rendered


def test_followup_never_includes_the_previous_query_text(
    client, db, settings, fake_ai, fake_connector
):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)

    _answer(client, token, seeded.conversation.id, _LATE)
    _answer(client, token, seeded.conversation.id, "only the top 3")

    assert fake_connector.runs[0] not in json.dumps(fake_ai.answer_calls[1])


def test_followup_briefing_carries_a_kpi_kind_and_name(
    client, db, settings, fake_ai
):
    seeded = seed_pipeline(db, settings)
    _insert_kpi(db, seeded.tenant.id)
    token = signin_as(db, client, seeded.user.id)

    _answer(
        client, token, seeded.conversation.id, "forecast accuracy for the last year"
    )
    _answer(client, token, seeded.conversation.id, "and by vendor")

    previous = fake_ai.answer_calls[1]["previous_result"]
    assert previous["kind"] == "kpi"
    assert previous["kpi_name"] == "Forecast accuracy (SMAPE)"


def test_followup_returns_a_new_table_and_message(client, db, settings):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)

    first = _answer(client, token, seeded.conversation.id, _LATE)
    second = _answer(client, token, seeded.conversation.id, "only the top 3")

    assert second["kind"] == "answer"
    assert second["message_id"] != first["message_id"]
    assert len(_logs(db, seeded.conversation.id)) == 2
    assert [
        m["kind"] for m in _messages(db, seeded.conversation.id)
    ] == [
        "question",
        "assumption",
        "question",
        "assumption",
    ]


def test_clarification_is_stored_and_returned(client, db, settings):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)

    answer = _answer(client, token, seeded.conversation.id, "unclear which one?")

    assert answer["kind"] == "clarification"
    assert answer["clarification"] == (
        "Which vendor do you mean, and for which period?"
    )
    assert _logs(db, seeded.conversation.id) == []
    messages = _messages(db, seeded.conversation.id)
    assert [message["kind"] for message in messages] == [
        "question",
        "clarification",
    ]
    assert messages[1]["content"]["text"] == answer["clarification"]
    assert messages[1]["query_log_id"] is None


def test_next_question_sees_the_clarification(client, db, settings, fake_ai):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)

    _answer(client, token, seeded.conversation.id, "unclear which one?")
    answer = _answer(client, token, seeded.conversation.id, _LATE)

    previous = fake_ai.answer_calls[1]["previous_result"]
    assert previous["kind"] == "clarification"
    assert previous["clarification"] == (
        "Which vendor do you mean, and for which period?"
    )
    assert answer["kind"] == "answer"


def test_semantic_layer_reaches_the_briefing(client, db, settings, fake_ai):
    seeded = seed_pipeline(db, settings, structure=_PLANT_STRUCTURE)
    _seed_semantic_table(db, seeded.tenant.id, "plant_master")
    other = make_tenant(db, "Globex")
    _seed_semantic_table(db, other, "globex_secret")
    fake_ai.scenario = "clarification"
    token = signin_as(db, client, seeded.user.id)

    _answer(client, token, seeded.conversation.id, "how many plants?")

    tables = fake_ai.answer_calls[0]["tables"]
    assert tables[0]["name"] == "plant_master"
    assert tables[0]["grain"] == "one row per plant"
    assert set(tables[0]) == {"name", "meaning", "grain", "columns", "joins"}
    assert set(tables[0]["columns"][0]) == {"name", "meaning"}
    assert tables[0]["columns"][1]["meaning"] == "The plant's display name"
    assert [table["name"] for table in tables] == ["plant_master"]


def test_pipeline_syncs_a_never_opened_semantic_layer(client, db, settings, fake_ai):
    seeded = seed_pipeline(db, settings, structure=_PLANT_STRUCTURE)
    fake_ai.scenario = "clarification"
    token = signin_as(db, client, seeded.user.id)

    _answer(client, token, seeded.conversation.id, "how many plants?")

    table = fake_ai.answer_calls[0]["tables"][0]
    assert table["name"] == "plant_master"
    assert [column["name"] for column in table["columns"]] == [
        "plant_id",
        "plant_name",
    ]


def _seed_semantic_table(db, tenant_id, name: str) -> None:
    db.execute(
        text(
            """
            insert into sl_tables (tenant_id, table_name, meaning, grain)
            values (:tenant_id, :name, 'A plant we run', 'one row per plant')
            """
        ),
        {"tenant_id": tenant_id, "name": name},
    )
    db.execute(
        text(
            """
            insert into sl_columns (tenant_id, sl_table_id, column_name, meaning)
            select :tenant_id, t.id, c.name, c.meaning
            from sl_tables t,
                 unnest(
                     cast(:names as text[]), cast(:meanings as text[])
                 ) as c(name, meaning)
            where t.tenant_id = :tenant_id and t.table_name = :table
            """
        ),
        {
            "tenant_id": tenant_id,
            "names": ["plant_id", "plant_name"],
            "meanings": ["The plant number", "The plant's display name"],
            "table": name,
        },
    )
    db.commit()
