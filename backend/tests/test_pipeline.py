"""The Question pipeline. The pipeline is the seam until the endpoints exist."""

import json
from dataclasses import asdict, dataclass
from datetime import date, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.ai import FakeAI
from app.connectors.fake import FakeConnector
from app.crypto import encrypt
from app.errors import AppError
from app.pipeline import answer_question
from app.repo import (
    ConversationRecord,
    TenantRecord,
    UserRecord,
    get_conversation,
    get_tenant,
    get_user_for_identity,
)
from tests.conftest import make_tenant, make_user

_TODAY = date(2026, 12, 5)
_LATE = "which vendors delivered late?"

_FIELDS = {
    "engine": "Google BigQuery",
    "method": "Local Google sign-in",
    "project_id": "demo-project",
    "dataset": "demo_dataset",
}
_STRUCTURE = {
    "tables": [
        {"name": "dim_vendor", "columns": ["vendor_id", "vendor_name", "country"]},
        {
            "name": "fact_monthly_po",
            "columns": [
                "vendor_id",
                "month",
                "po_units",
                "promised_date",
                "delivered_date",
            ],
        },
        {"name": "fact_monthly_forecast", "columns": ["vendor_id", "month", "forecast_units"]},
    ]
}
_KPI = {
    "name": "Forecast accuracy (SMAPE)",
    "grain": "monthly",
    "time_column": "month",
    "formula": "100 minus SMAPE of forecast units against actual units",
    "unit": "%",
    "default_period_days": 365,
}


@dataclass(frozen=True)
class Seeded:
    tenant: TenantRecord
    user: UserRecord
    conversation: ConversationRecord


@pytest.fixture(autouse=True)
def _crypto(monkeypatch, settings):
    monkeypatch.setattr("app.crypto.get_settings", lambda: settings)


def seed(
    db: Session,
    *,
    connected: bool = True,
    model_status: str = "working",
    structure: dict | None = None,
) -> Seeded:
    tenant_id = make_tenant(db)
    user_id = make_user(db, tenant_id, role="user")
    db.execute(
        text(
            """
            insert into data_sources
                (tenant_id, engine, method, fields, status, last_structure)
            values
                (:tenant_id, 'Google BigQuery', 'Local Google sign-in',
                 cast(:fields as jsonb), :status, cast(:structure as jsonb))
            """
        ),
        {
            "tenant_id": tenant_id,
            "fields": json.dumps(_FIELDS),
            "status": "connected" if connected else "not_connected",
            "structure": json.dumps(_STRUCTURE if structure is None else structure),
        },
    )
    db.execute(
        text(
            """
            insert into model_settings
                (tenant_id, provider, model_name, address, api_key_encrypted,
                 status)
            values
                (:tenant_id, 'gemini', 'gemini-2.0-flash', '', :key, :status)
            """
        ),
        {
            "tenant_id": tenant_id,
            "key": encrypt("sk-test"),
            "status": model_status,
        },
    )
    conversation_id = db.execute(
        text(
            """
            insert into conversations (tenant_id, user_id, title)
            values (:tenant_id, :user_id, 'New conversation')
            returning id
            """
        ),
        {"tenant_id": tenant_id, "user_id": user_id},
    ).scalar_one()
    db.commit()
    return Seeded(
        tenant=get_tenant(db, tenant_id),
        user=get_user_for_identity(db, user_id),
        conversation=get_conversation(db, tenant_id, conversation_id, user_id),
    )


def _insert_kpi(db: Session, tenant_id) -> None:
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
        {"tenant_id": tenant_id, **_KPI},
    )
    db.commit()


def ask(db, seeded, question, *, ai=None, connector=None):
    connector = connector or FakeConnector()
    answer = answer_question(
        db,
        seeded.tenant,
        seeded.user,
        seeded.conversation,
        question,
        ai=ai or FakeAI(),
        connector_factory=lambda fields: connector,
        today=_TODAY,
    )
    return answer, connector


def _messages(db, seeded):
    return db.execute(
        text(
            "select role, kind, content, query_log_id from messages "
            "where conversation_id = :id order by created_at, id"
        ),
        {"id": seeded.conversation.id},
    ).mappings().all()


def _logs(db, seeded):
    return db.execute(
        text("select * from query_log where conversation_id = :id"),
        {"id": seeded.conversation.id},
    ).mappings().all()


def _answer_json(query: str, assumption: str = "I assumed the obvious.") -> str:
    return json.dumps(
        {"kind": "answer", "query_text": query, "assumption": assumption}
    )


# 1. The happy path


def test_question_produces_a_result_table_and_two_messages(db):
    seeded = seed(db)

    answer, _ = ask(db, seeded, _LATE)

    assert answer.kind == "answer"
    assert answer.assumption
    assert answer.row_count == 9
    assert answer.columns == [
        "vendor_id",
        "month",
        "po_units",
        "promised_date",
        "delivered_date",
    ]
    messages = _messages(db, seeded)
    assert [message["role"] for message in messages] == ["user", "assistant"]
    assert messages[0]["content"]["text"] == _LATE
    assert messages[1]["kind"] == "assumption"


def test_every_answer_writes_one_query_log_row(db):
    seeded = seed(db)

    ask(db, seeded, _LATE)

    logs = _logs(db, seeded)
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


def test_answer_never_contains_the_query(db):
    seeded = seed(db)

    answer, _ = ask(db, seeded, _LATE)

    rendered = json.dumps(asdict(answer), default=str).lower()
    assert "select " not in rendered
    assert "{{period_start}}" not in rendered


# 2. Clarification and KPI


def test_clarification_writes_a_message_and_no_query_log(db):
    seeded = seed(db)

    answer, connector = ask(db, seeded, "unclear which one?")

    assert answer.kind == "clarification"
    assert answer.clarification
    assert _logs(db, seeded) == []
    assert connector.runs == []
    assert [message["kind"] for message in _messages(db, seeded)] == [
        "question",
        "clarification",
    ]


def test_kpi_answer_stores_a_note_and_matches_the_kpi(db):
    seeded = seed(db)
    _insert_kpi(db, seeded.tenant.id)

    answer, _ = ask(db, seeded, "forecast accuracy for the last year")

    assert answer.kind == "kpi"
    assert answer.kpi_name == "Forecast accuracy (SMAPE)"
    assert answer.assumption is None
    log = _logs(db, seeded)[0]
    assert log["verdict"] == "kpi_matched"
    assert log["kpi_id"] is not None
    assert log["period_days"] == 365
    assert _messages(db, seeded)[-1]["kind"] == "kpi_note"


# 3. The AI is not trusted


def test_malformed_ai_json_is_a_plain_failure(db):
    seeded = seed(db)
    ai = FakeAI()
    ai.raw_answer = "{not json"

    with pytest.raises(AppError) as raised:
        ask(db, seeded, _LATE, ai=ai)

    assert raised.value.code == "ai_malformed"
    log = _logs(db, seeded)[0]
    assert log["result"] == "failed"
    assert log["query_text"] is None


def test_a_prose_wrapped_ai_reply_still_answers(db):
    seeded = seed(db)
    ai = FakeAI()
    ai.raw_answer = (
        "Here is the answer:\n"
        + _answer_json("select * from dim_vendor")
        + "\nLet me know if that helps."
    )

    answer, _ = ask(db, seeded, _LATE, ai=ai)

    assert answer.kind == "answer"
    log = _logs(db, seeded)[0]
    assert log["result"] == "succeeded"
    assert "dim_vendor" in log["query_text"]


@pytest.mark.parametrize(
    ("query", "code"),
    [
        ("delete from fact_monthly_po", "query_not_read_only"),
        ("select * from payroll_secrets", "table_not_allowed"),
        ("select 1; select 2", "query_multiple_statements"),
    ],
)
def test_untrusted_query_is_refused_and_never_runs(db, query, code):
    seeded = seed(db)
    ai = FakeAI()
    ai.raw_answer = _answer_json(query)

    with pytest.raises(AppError) as raised:
        ask(db, seeded, _LATE, ai=ai)

    assert raised.value.code == code
    assert _logs(db, seeded)[0]["result"] == "failed"


def test_row_cap_reaches_the_connector(db):
    seeded = seed(db)
    ai = FakeAI()
    ai.raw_answer = _answer_json("select * from dim_vendor")

    _, connector = ask(db, seeded, _LATE, ai=ai)

    assert connector.runs[0].endswith("LIMIT 10000")


def test_briefing_carries_structure_not_rows(db):
    seeded = seed(db)
    ai = FakeAI()

    ask(db, seeded, _LATE, ai=ai)

    briefing = ai.answer_calls[0]
    rendered = json.dumps(briefing)
    assert briefing["question"] == _LATE
    assert briefing["dialect"] == "bigquery"
    assert briefing["maximum_period_days"] == 730
    assert "Northwind Traders" not in rendered
    assert "Globex" not in rendered


# 4. Trimming


_PLANT_STRUCTURE = {
    "tables": [{"name": "plant_master", "columns": ["plant_id", "plant_name"]}]
}


def _seed_semantic_table(db: Session, tenant_id, name: str) -> None:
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


def test_semantic_layer_reaches_the_briefing(db):
    seeded = seed(db, structure=_PLANT_STRUCTURE)
    _seed_semantic_table(db, seeded.tenant.id, "plant_master")
    other = make_tenant(db, "Globex")
    _seed_semantic_table(db, other, "globex_secret")
    ai = FakeAI()
    ai.scenario = "clarification"

    ask(db, seeded, "how many plants?", ai=ai)

    tables = ai.answer_calls[0]["tables"]
    assert tables[0]["name"] == "plant_master"
    assert tables[0]["columns"][1]["meaning"] == "The plant's display name"
    assert [table["name"] for table in tables] == ["plant_master"]


def test_pipeline_syncs_a_never_opened_semantic_layer(db):
    seeded = seed(db, structure=_PLANT_STRUCTURE)
    ai = FakeAI()
    ai.scenario = "clarification"

    ask(db, seeded, "how many plants?", ai=ai)

    table = ai.answer_calls[0]["tables"][0]
    assert table["name"] == "plant_master"
    assert [column["name"] for column in table["columns"]] == [
        "plant_id",
        "plant_name",
    ]


# 4. Trimming


def test_long_question_is_trimmed_with_a_note(db):
    seeded = seed(db)
    ai = FakeAI()
    ai.period_days = 1825

    answer, _ = ask(db, seeded, _LATE, ai=ai)

    assert answer.trimmed is True
    assert "limited to the last 730 days" in answer.assumption
    log = _logs(db, seeded)[0]
    assert log["trimmed"] is True
    assert "'2024-12-05'" in log["query_text"]
    assert "'2026-12-05'" in log["query_text"]


def test_changed_maximum_period_trims_the_ask_path(db):
    seeded = seed(db)
    db.execute(
        text(
            "insert into tenant_settings (tenant_id, maximum_period_days) "
            "values (:tenant, 180)"
        ),
        {"tenant": seeded.tenant.id},
    )
    db.commit()
    ai = FakeAI()
    ai.period_days = 1825

    answer, connector = ask(db, seeded, _LATE, ai=ai)

    start = (_TODAY - timedelta(days=180)).isoformat()
    assert answer.trimmed is True
    assert "limited to the last 180 days" in answer.assumption
    log = _logs(db, seeded)[0]
    assert log["trimmed"] is True
    assert log["period_days"] == 180
    assert f"'{start}'" in log["query_text"]
    assert f"'{_TODAY.isoformat()}'" in log["query_text"]
    assert f"'{start}'" in connector.runs[0]
    assert f"'{_TODAY.isoformat()}'" in connector.runs[0]


# 5. The one retry


def test_one_transient_failure_retries_once(db):
    seeded = seed(db)
    connector = FakeConnector(fail_runs=1)

    answer, _ = ask(db, seeded, _LATE, connector=connector)

    assert answer.kind == "answer"
    assert len(connector.runs) == 2
    log = _logs(db, seeded)[0]
    assert log["result"] == "succeeded_after_retry"
    assert log["retry_note"]


def test_second_failure_is_reported_plainly(db):
    seeded = seed(db)
    connector = FakeConnector(fail_runs=2)

    with pytest.raises(AppError) as raised:
        ask(db, seeded, _LATE, connector=connector)

    assert raised.value.code == "query_failed"
    assert "select" not in raised.value.message.lower()
    assert len(connector.runs) == 2
    assert _logs(db, seeded)[0]["result"] == "failed"


# 6. Prerequisites


def test_asking_without_a_connected_data_source_is_refused(db):
    seeded = seed(db, connected=False)

    with pytest.raises(AppError) as raised:
        ask(db, seeded, _LATE)

    assert raised.value.code == "data_source_not_connected"
    assert raised.value.status == 409
    assert _messages(db, seeded) == []


def test_asking_without_a_working_model_is_refused(db):
    seeded = seed(db, model_status="not_set")

    with pytest.raises(AppError) as raised:
        ask(db, seeded, _LATE)

    assert raised.value.code == "model_not_configured"
    assert raised.value.status == 409
    assert _messages(db, seeded) == []

def test_first_question_has_no_previous_result(db):
    seeded = seed(db)
    ai = FakeAI()

    ask(db, seeded, _LATE, ai=ai)

    assert ai.answer_calls[0]["previous_result"] is None


def test_followup_briefing_contains_previous_question_and_columns(db):
    seeded = seed(db)
    ai = FakeAI()

    ask(db, seeded, _LATE, ai=ai)
    ask(db, seeded, "only the top 3", ai=ai)

    previous = ai.answer_calls[1]["previous_result"]
    assert previous["question"] == _LATE
    assert previous["columns"] == [
        "vendor_id",
        "month",
        "po_units",
        "promised_date",
        "delivered_date",
    ]
    assert previous["kind"] == "table"


def test_followup_briefing_contains_no_rows(db):
    seeded = seed(db)
    ai = FakeAI()

    ask(db, seeded, _LATE, ai=ai)
    ask(db, seeded, "only the top 3", ai=ai)

    rendered = json.dumps(ai.answer_calls[1])
    for value in ("Northwind Traders", "Globex GmbH", "2026-07-10"):
        assert value not in rendered


def test_followup_never_includes_the_previous_query_text(db):
    seeded = seed(db)
    ai = FakeAI()
    connector = FakeConnector()

    ask(db, seeded, _LATE, ai=ai, connector=connector)
    ask(db, seeded, "only the top 3", ai=ai, connector=connector)

    assert connector.runs[0] not in json.dumps(ai.answer_calls[1])


def test_followup_briefing_carries_a_kpi_kind_and_name(db):
    seeded = seed(db)
    _insert_kpi(db, seeded.tenant.id)
    ai = FakeAI()

    ask(db, seeded, "forecast accuracy for the last year", ai=ai)
    ask(db, seeded, "and by vendor", ai=ai)

    previous = ai.answer_calls[1]["previous_result"]
    assert previous["kind"] == "kpi"
    assert previous["kpi_name"] == "Forecast accuracy (SMAPE)"


def test_followup_returns_a_new_table_and_message(db):
    seeded = seed(db)

    first, _ = ask(db, seeded, _LATE)
    second, _ = ask(db, seeded, "only the top 3")

    assert second.kind == "answer"
    assert second.message_id != first.message_id
    assert len(_logs(db, seeded)) == 2
    assert [m["kind"] for m in _messages(db, seeded)] == [
        "question",
        "assumption",
        "question",
        "assumption",
    ]

def test_clarification_is_stored_and_returned(db):
    seeded = seed(db)

    answer, connector = ask(db, seeded, "unclear which one?")

    assert answer.kind == "clarification"
    assert answer.clarification == "Which vendor do you mean, and for which period?"
    assert _logs(db, seeded) == []
    messages = _messages(db, seeded)
    assert [message["kind"] for message in messages] == [
        "question",
        "clarification",
    ]
    assert messages[1]["content"]["text"] == answer.clarification
    assert messages[1]["query_log_id"] is None
    assert connector.runs == []

def test_next_question_sees_the_clarification(db):
    seeded = seed(db)
    ai = FakeAI()

    ask(db, seeded, "unclear which one?", ai=ai)
    answer, _ = ask(db, seeded, _LATE, ai=ai)

    previous = ai.answer_calls[1]["previous_result"]
    assert previous["kind"] == "clarification"
    assert previous["clarification"] == (
        "Which vendor do you mean, and for which period?"
    )
    assert answer.kind == "answer"


def test_clarification_does_not_break_the_thread(db):
    seeded = seed(db)

    ask(db, seeded, "unclear which one?")
    answer, _ = ask(db, seeded, "which vendors exist?")

    assert answer.kind == "answer"
    assert [message["kind"] for message in _messages(db, seeded)] == [
        "question",
        "clarification",
        "question",
        "assumption",
    ]
