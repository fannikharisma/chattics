"""Conversations and the Assumption verdict, through the HTTP seam."""

import json
from datetime import datetime

from sqlalchemy import text

from app.repo import CONVERSATION_PLACEHOLDER_TITLE
from tests.conftest import (
    auth,
    make_platform_admin,
    make_user,
    seed_pipeline,
    set_selected_tenant,
    signin_as,
)

_LATE = "which vendors delivered late?"


def _ask(client, token, conversation_id, question=_LATE):
    return client.post(
        f"/api/conversations/{conversation_id}/messages",
        json={"question": question},
        headers=auth(token),
    )


def _insert_kpi(db, tenant_id, name="Forecast accuracy (SMAPE)"):
    db.execute(
        text(
            """
            insert into kpis
                (tenant_id, name, grain, time_column, formula, unit,
                 default_period_days)
            values (:tenant_id, :name, 'monthly', 'month', 'plain formula', '%', 365)
            """
        ),
        {"tenant_id": tenant_id, "name": name},
    )
    db.commit()


def test_create_returns_an_empty_conversation(client, db, settings):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)

    created = client.post("/api/conversations", headers=auth(token))

    assert created.status_code == 201
    listed = client.get("/api/conversations", headers=auth(token)).json()
    assert listed[0]["id"] == created.json()["id"]
    assert listed[0]["title"] == CONVERSATION_PLACEHOLDER_TITLE


def test_list_shows_only_my_conversations(client, db, settings):
    seeded = seed_pipeline(db, settings)
    other_id = make_user(db, seeded.tenant.id, "user", "other@pipeline.test")
    other_token = signin_as(db, client, other_id)
    token = signin_as(db, client, seeded.user.id)

    created = client.post("/api/conversations", headers=auth(other_token)).json()

    mine = client.get("/api/conversations", headers=auth(token)).json()
    theirs = client.get("/api/conversations", headers=auth(other_token)).json()
    assert [item["id"] for item in mine] == [str(seeded.conversation.id)]
    assert [item["id"] for item in theirs] == [created["id"]]

def test_first_question_becomes_the_title(client, db, settings):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)

    assert _ask(client, token, seeded.conversation.id).status_code == 200

    assert client.get("/api/conversations", headers=auth(token)).json()[0]["title"] == _LATE


def test_ask_returns_the_result_table_without_the_query(client, db, settings):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)

    response = _ask(client, token, seeded.conversation.id)

    body = response.json()
    assert response.status_code == 200
    assert body["kind"] == "answer"
    assert body["assumption"]
    assert body["columns"][0] == "vendor_id"
    assert len(body["rows"]) == 9
    assert "select" not in response.text.lower()


def test_messages_are_ordered_and_carry_the_verdict(client, db, settings):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)
    _ask(client, token, seeded.conversation.id)

    response = client.get(
        f"/api/conversations/{seeded.conversation.id}", headers=auth(token)
    )

    messages = response.json()
    assert response.status_code == 200
    assert [message["kind"] for message in messages] == ["question", "assumption"]
    assert messages[0]["text"] == _LATE
    assert messages[1]["verdict"] == "no_answer"
    assert "select" not in response.text.lower()


def test_verdict_is_recorded_once(client, db, settings):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)
    message_id = _ask(client, token, seeded.conversation.id).json()["message_id"]

    first = client.post(
        f"/api/messages/{message_id}/assumption-verdict",
        json={"verdict": "yes"},
        headers=auth(token),
    )
    second = client.post(
        f"/api/messages/{message_id}/assumption-verdict",
        json={"verdict": "no"},
        headers=auth(token),
    )

    assert first.json() == {"verdict": "confirmed"}
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "verdict_already_recorded"


def test_no_is_recorded_as_rejected(client, db, settings):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)
    message_id = _ask(client, token, seeded.conversation.id).json()["message_id"]

    response = client.post(
        f"/api/messages/{message_id}/assumption-verdict",
        json={"verdict": "no"},
        headers=auth(token),
    )

    assert response.json() == {"verdict": "rejected"}


def test_kpi_note_rejects_a_verdict(client, db, settings):
    seeded = seed_pipeline(db, settings)
    _insert_kpi(db, seeded.tenant.id)
    token = signin_as(db, client, seeded.user.id)

    asked = _ask(client, token, seeded.conversation.id, "forecast accuracy")
    response = client.post(
        f"/api/messages/{asked.json()['message_id']}/assumption-verdict",
        json={"verdict": "yes"},
        headers=auth(token),
    )

    assert asked.json()["kind"] == "kpi"
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "verdict_not_allowed"


def test_another_users_conversation_is_invisible(client, db, settings):
    seeded = seed_pipeline(db, settings)
    other_id = make_user(db, seeded.tenant.id, "user", "other@pipeline.test")
    token = signin_as(db, client, other_id)

    assert client.get(
        f"/api/conversations/{seeded.conversation.id}", headers=auth(token)
    ).status_code == 404
    assert _ask(client, token, seeded.conversation.id).status_code == 404
    assert client.get("/api/conversations", headers=auth(token)).json() == []


def test_another_users_message_cannot_be_verdicted(client, db, settings):
    seeded = seed_pipeline(db, settings)
    message_id = _ask(
        client, signin_as(db, client, seeded.user.id), seeded.conversation.id
    ).json()["message_id"]
    other_id = make_user(db, seeded.tenant.id, "user", "other@pipeline.test")
    token = signin_as(db, client, other_id)

    response = client.post(
        f"/api/messages/{message_id}/assumption-verdict",
        json={"verdict": "yes"},
        headers=auth(token),
    )

    assert response.status_code == 404


def test_another_tenants_conversation_is_invisible(client, db, settings):
    seeded = seed_pipeline(db, settings)
    other = seed_pipeline(db, settings, name="Other Foods")
    token = signin_as(db, client, other.user.id)

    assert client.get(
        f"/api/conversations/{seeded.conversation.id}", headers=auth(token)
    ).status_code == 404


def test_platform_admin_asks_inside_the_selected_tenant(client, db, settings):
    seeded = seed_pipeline(db, settings)
    admin_id = make_platform_admin(db)
    token = signin_as(db, client, admin_id)
    set_selected_tenant(client, token, seeded.tenant.id)

    conversation_id = client.post("/api/conversations", headers=auth(token)).json()["id"]
    response = _ask(client, token, conversation_id)

    log = db.execute(text("select tenant_id, user_id from query_log")).mappings().one()
    assert response.status_code == 200
    assert log["tenant_id"] == seeded.tenant.id
    assert log["user_id"] == admin_id


def test_conversation_list_is_ordered_by_recent_activity(client, db, settings):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)
    second = client.post("/api/conversations", headers=auth(token)).json()["id"]
    third = client.post("/api/conversations", headers=auth(token)).json()["id"]
    db.execute(
        text(
            "update conversations set updated_at = now() - interval '2 days' "
            "where id = :id"
        ),
        {"id": seeded.conversation.id},
    )
    db.execute(
        text(
            "update conversations set updated_at = now() - interval '1 day' "
            "where id = :id"
        ),
        {"id": second},
    )
    db.commit()

    listed = client.get("/api/conversations", headers=auth(token)).json()
    assert [item["id"] for item in listed] == [
        third,
        second,
        str(seeded.conversation.id),
    ]

    assert _ask(client, token, seeded.conversation.id).status_code == 200

    listed = client.get("/api/conversations", headers=auth(token)).json()
    assert listed[0]["id"] == str(seeded.conversation.id)


def test_title_comes_from_the_first_question(client, db, settings):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)
    question = "which vendors delivered late " + "and why " * 20

    assert _ask(client, token, seeded.conversation.id, question).status_code == 200

    title = client.get("/api/conversations", headers=auth(token)).json()[0]["title"]
    assert title == question[:60]

    assert (
        _ask(client, token, seeded.conversation.id, "only the top 3").status_code
        == 200
    )

    again = client.get("/api/conversations", headers=auth(token)).json()[0]["title"]
    assert again == question[:60]


def test_grouping_data_is_returned(client, db, settings):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)

    item = client.get("/api/conversations", headers=auth(token)).json()[0]

    parsed = datetime.fromisoformat(item["updated_at"])
    assert parsed.tzinfo is not None


def test_second_failure_reports_plainly_and_allows_retry(
    client, db, settings, fake_connector
):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)
    fake_connector._fail_runs = 2

    first = _ask(client, token, seeded.conversation.id)

    assert first.status_code == 500
    assert "select" not in first.text.lower()
    assert (
        db.execute(
            text(
                "select result from query_log where tenant_id = :tenant "
                "order by created_at desc limit 1"
            ),
            {"tenant": seeded.tenant.id},
        ).scalar_one()
        == "failed"
    )

    second = _ask(client, token, seeded.conversation.id)

    assert second.status_code == 200
    assert second.json()["kind"] == "answer"


def test_retry_does_not_repeat_on_validation_errors(
    client, db, settings, fake_ai, fake_connector
):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)
    fake_ai.raw_answer = json.dumps(
        {
            "kind": "answer",
            "query_text": "select * from payroll_secrets",
            "assumption": "I used a table that is not allowed.",
        }
    )

    response = _ask(client, token, seeded.conversation.id)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "table_not_allowed"
    assert fake_connector.runs == []
