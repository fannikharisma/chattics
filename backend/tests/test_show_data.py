"""Show data (ticket 10): re-run a saved answer's Query, never the AI."""

from sqlalchemy import text

from app.connectors import fake as fake_tables
from tests.conftest import (
    auth,
    make_tenant,
    make_user,
    seed_pipeline,
    signin_as,
)

_LATE = "which vendors delivered late?"


def _answered(client, db, settings, fake_ai):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)
    response = client.post(
        f"/api/conversations/{seeded.conversation.id}/messages",
        json={"question": _LATE},
        headers=auth(token),
    )
    assert response.status_code == 200, response.text
    return seeded, token, response.json()


def _show(client, token, message_id):
    return client.post(
        f"/api/messages/{message_id}/show-data", headers=auth(token)
    )


def _query_log_count(db, tenant):
    return db.execute(
        text("select count(*) from query_log where tenant_id = :tenant"),
        {"tenant": tenant},
    ).scalar_one()


def _stored_query(db):
    return db.execute(
        text("select query_text from query_log order by created_at desc, id desc limit 1")
    ).scalar_one()


def test_show_data_reruns_the_stored_query_without_the_ai(
    client, db, settings, fake_ai, fake_connector
):
    seeded, token, answer = _answered(client, db, settings, fake_ai)
    stored = _stored_query(db)
    calls = len(fake_ai.answer_calls)
    logs = _query_log_count(db, seeded.tenant.id)
    runs = len(fake_connector.runs)

    response = _show(client, token, answer["message_id"])

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["columns"] == answer["columns"]
    assert body["rows"] == answer["rows"]
    assert body["row_count"] == answer["row_count"]
    assert body["assumption"] == answer["assumption"]
    assert fake_connector.runs[runs:] == [stored]
    assert len(fake_ai.answer_calls) == calls
    assert _query_log_count(db, seeded.tenant.id) == logs


def test_show_data_returns_fresh_rows(client, db, settings, fake_ai, monkeypatch):
    _, token, answer = _answered(client, db, settings, fake_ai)
    stored = _stored_query(db)
    columns, rows = fake_tables._TABLES["fact_monthly_po"]
    changed = [list(row) for row in rows]
    changed[0][2] = 42
    monkeypatch.setitem(fake_tables._TABLES, "fact_monthly_po", (columns, changed))

    response = _show(client, token, answer["message_id"])

    assert response.status_code == 200, response.text
    assert response.json()["rows"][0][2] == 42
    assert _stored_query(db) == stored


def test_show_data_denied_for_clarification_or_failed_answer(
    client, db, settings, fake_ai, fake_connector
):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)
    clarified = client.post(
        f"/api/conversations/{seeded.conversation.id}/messages",
        json={"question": "unclear which one?"},
        headers=auth(token),
    )
    assert clarified.json()["kind"] == "clarification"

    denied = _show(client, token, clarified.json()["message_id"])
    assert denied.status_code == 409
    assert denied.json()["error"]["code"] == "no_result_to_show"

    fake_connector._fail_runs = 2
    failed = client.post(
        f"/api/conversations/{seeded.conversation.id}/messages",
        json={"question": _LATE},
        headers=auth(token),
    )
    assert failed.status_code == 500
    log_id = db.execute(
        text(
            "select id from query_log "
            "where tenant_id = :tenant and result = 'failed'"
        ),
        {"tenant": seeded.tenant.id},
    ).scalar_one()
    message_id = db.execute(
        text(
            """
            insert into messages
                (tenant_id, conversation_id, role, kind, content, query_log_id)
            values (:tenant_id, :conversation_id, 'assistant', 'assumption',
                    '{}'::jsonb, :query_log_id)
            returning id
            """
        ),
        {
            "tenant_id": seeded.tenant.id,
            "conversation_id": seeded.conversation.id,
            "query_log_id": log_id,
        },
    ).scalar_one()
    db.commit()

    denied = _show(client, token, message_id)
    assert denied.status_code == 409
    assert denied.json()["error"]["code"] == "no_result_to_show"


def test_show_data_is_owner_and_tenant_scoped(client, db, settings, fake_ai):
    seeded, token, answer = _answered(client, db, settings, fake_ai)
    colleague = make_user(db, seeded.tenant.id, "user", "other@pipeline.test")
    colleague_token = signin_as(db, client, colleague)
    assert _show(client, colleague_token, answer["message_id"]).status_code == 404

    other_tenant = make_tenant(db, "Other Foods")
    outsider = make_user(db, other_tenant, "user", "other@other.test")
    outsider_token = signin_as(db, client, outsider)
    assert _show(client, outsider_token, answer["message_id"]).status_code == 404


def test_show_data_keeps_the_period_substitution(
    client, db, settings, fake_ai, fake_connector
):
    fake_ai.period_days = 5000
    seeded, token, answer = _answered(client, db, settings, fake_ai)
    stored = _stored_query(db)

    assert answer["trimmed"] is True
    assert "{{period_start}}" not in stored
    assert "{{period_end}}" not in stored
    assert db.execute(
        text(
            "select period_days from query_log "
            "where tenant_id = :tenant"
        ),
        {"tenant": seeded.tenant.id},
    ).scalar_one() == 730

    response = _show(client, token, answer["message_id"])

    assert response.status_code == 200, response.text
    assert fake_connector.runs[-1] == stored
    assert "{{period_start}}" not in fake_connector.runs[-1]