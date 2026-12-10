"""Datasets ticket 14: save, list, live re-run, rename and guarded delete."""

import re
from datetime import date, timedelta
from uuid import UUID

from sqlalchemy import text

from tests.conftest import (
    auth,
    make_platform_admin,
    make_user,
    seed_pipeline,
    set_selected_tenant,
    signin_as,
)

_LATE = "which vendors delivered late?"
_DATE_RANGE = re.compile(
    r"between '([0-9-]{10})' and '([0-9-]{10})'", re.IGNORECASE
)


def _answered(client, db, settings):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)
    response = client.post(
        f"/api/conversations/{seeded.conversation.id}/messages",
        json={"question": _LATE},
        headers=auth(token),
    )
    assert response.status_code == 200, response.text
    return seeded, token, response.json()


def _save(client, token, message_id, name="Late deliveries"):
    return client.post(
        "/api/datasets",
        json={"message_id": message_id, "name": name},
        headers=auth(token),
    )


def _datasets(db):
    return db.execute(
        text(
            """
            select id, tenant_id, user_id, name, question, query_template,
                   period_days, query_text, source_message_id, created_at
            from datasets
            order by created_at, id
            """
        )
    ).mappings().all()


def test_save_from_result_creates_private_dataset(client, db, settings):
    seeded, token, answer = _answered(client, db, settings)
    log = db.execute(
        text(
            """
            select question, query_template, period_days, query_text
            from query_log
            where id = (
                select query_log_id from messages where id = :message_id
            )
            """
        ),
        {"message_id": answer["message_id"]},
    ).mappings().one()

    response = _save(client, token, answer["message_id"])

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["name"] == "Late deliveries"
    assert body["question"] == log["question"]
    assert body["period_days"] == log["period_days"]
    assert "query_template" not in body
    assert "query_text" not in body

    rows = _datasets(db)
    assert len(rows) == 1
    row = rows[0]
    assert body["id"] == str(row["id"])
    assert row["tenant_id"] == seeded.tenant.id
    assert row["user_id"] == seeded.user.id
    assert row["question"] == log["question"]
    assert row["query_template"] == log["query_template"]
    assert row["period_days"] == log["period_days"]
    assert row["query_text"] == log["query_text"]
    assert row["source_message_id"] == UUID(answer["message_id"])


def test_cannot_save_someone_elses_result(client, db, settings):
    seeded, _, answer = _answered(client, db, settings)
    colleague = make_user(
        db, seeded.tenant.id, "user", "other@pipeline.test"
    )

    response = _save(
        client, signin_as(db, client, colleague), answer["message_id"]
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
    assert _datasets(db) == []


def test_non_answer_is_rejected(client, db, settings):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)
    clarified = client.post(
        f"/api/conversations/{seeded.conversation.id}/messages",
        json={"question": "unclear which one?"},
        headers=auth(token),
    )
    assert clarified.status_code == 200, clarified.text
    assert clarified.json()["kind"] == "clarification"

    response = _save(
        client, token, clarified.json()["message_id"]
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "no_result_to_save"
    assert _datasets(db) == []


def test_blank_name_is_rejected(client, db, settings):
    _, token, answer = _answered(client, db, settings)

    response = _save(client, token, answer["message_id"], name="   ")

    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "dataset_name_required"
    assert error["fields"]["name"]
    assert _datasets(db) == []


def test_names_are_unique_per_user_case_insensitively(client, db, settings):
    seeded, token, answer = _answered(client, db, settings)

    first = _save(client, token, answer["message_id"], "Late deliveries")
    assert first.status_code == 201, first.text

    duplicate = _save(client, token, answer["message_id"], "LATE DELIVERIES")
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "dataset_name_taken"
    assert len(_datasets(db)) == 1

    colleague = make_user(
        db, seeded.tenant.id, "user", "colleague@northwind.test"
    )
    colleague_token = signin_as(db, client, colleague)
    conversation = client.post(
        "/api/conversations", headers=auth(colleague_token)
    )
    assert conversation.status_code == 201, conversation.text
    asked = client.post(
        f"/api/conversations/{conversation.json()['id']}/messages",
        json={"question": _LATE},
        headers=auth(colleague_token),
    )
    assert asked.status_code == 200, asked.text

    allowed = _save(
        client, colleague_token, asked.json()["message_id"]
    )
    assert allowed.status_code == 201, allowed.text
    assert len(_datasets(db)) == 2

