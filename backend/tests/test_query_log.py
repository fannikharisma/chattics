"""Ticket 13, step 1: the Query Log read endpoints."""

import json
from datetime import datetime, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.conftest import (
    auth,
    make_platform_admin,
    make_tenant,
    make_user,
    seed_pipeline,
    signin_as,
)

_CHECKS = {
    "read_only": "The Query only reads data.",
    "allowed_tables": "Every table used is part of your Data Source.",
    "maximum_period": (
        "The Query covers the last 90 days, within the Tenant's Maximum Period."
    ),
    "row_limit": "At most 10,000 rows are returned.",
}


def _tenant_admin(db: Session, tenant_id):
    return make_user(
        db, tenant_id, role="tenant_admin", email="admin@northwind.test"
    )


def _insert_entry(
    db: Session,
    tenant_id,
    user_id,
    *,
    question: str = "How many orders?",
    query_text: str | None = "select 1",
    verdict: str = "no_answer",
    result: str = "succeeded",
    created_at: datetime | None = None,
    conversation_id=None,
    kpi_id=None,
    assumption_text: str | None = None,
    trimmed: bool = False,
    period_days: int | None = 90,
    retry_note: str | None = None,
    checks: dict[str, str] | None = None,
    row_count: int | None = 5,
    duration_ms: int | None = 120,
    error_message: str | None = None,
):
    entry_id = db.execute(
        text(
            """
            insert into query_log
                (tenant_id, user_id, conversation_id, question, query_text,
                 period_days, kpi_id, assumption_text, verdict, result,
                 row_count, duration_ms, trimmed, retry_note, checks,
                 error_message, created_at)
            values
                (:tenant_id, :user_id, :conversation_id, :question, :query_text,
                 :period_days, :kpi_id, :assumption_text, :verdict, :result,
                 :row_count, :duration_ms, :trimmed, :retry_note,
                 cast(:checks as jsonb), :error_message, :created_at)
            returning id
            """
        ),
        {
            "tenant_id": tenant_id,
            "user_id": user_id,
            "conversation_id": conversation_id,
            "question": question,
            "query_text": query_text,
            "period_days": period_days,
            "kpi_id": kpi_id,
            "assumption_text": assumption_text,
            "verdict": verdict,
            "result": result,
            "row_count": row_count,
            "duration_ms": duration_ms,
            "trimmed": trimmed,
            "retry_note": retry_note,
            "checks": json.dumps(_CHECKS if checks is None else checks),
            "error_message": error_message,
            "created_at": created_at or datetime(2026, 12, 1, 12, 0),
        },
    ).scalar_one()
    db.commit()
    return entry_id


# 1. Listing


def test_list_returns_expected_columns_and_order(client, db):
    tenant_id = make_tenant(db)
    user_id = make_user(db, tenant_id)
    admin_id = _tenant_admin(db, tenant_id)
    older = _insert_entry(
        db, tenant_id, user_id, question="First", created_at=datetime(2026, 12, 1, 9)
    )
    newer = _insert_entry(
        db, tenant_id, user_id, question="Second", created_at=datetime(2026, 12, 1, 10)
    )

    response = client.get("/api/query-log", headers=auth(signin_as(db, client, admin_id)))

    assert response.status_code == 200
    body = response.json()
    assert [row["id"] for row in body["items"]] == [str(newer), str(older)]
    assert body["total"] == 2
    assert body["limit"] == 50
    assert body["offset"] == 0
    row = body["items"][0]
    assert row["asked_by"]["name"] == "User"
    assert row["asked_by"]["role"] == "user"
    assert row["verdict"] == "no_answer"
    assert row["result"] == "succeeded"
    assert "query_text" not in response.text


def test_search_matches_question_text(client, db):
    tenant_id = make_tenant(db)
    user_id = make_user(db, tenant_id)
    admin_id = _tenant_admin(db, tenant_id)
    _insert_entry(db, tenant_id, user_id, question="Which vendors delivered late?")
    _insert_entry(db, tenant_id, user_id, question="Revenue by month")
    token = signin_as(db, client, admin_id)

    found = client.get("/api/query-log?search=LATE", headers=auth(token))

    assert found.status_code == 200
    assert [row["question"] for row in found.json()["items"]] == [
        "Which vendors delivered late?"
    ]

    empty = client.get("/api/query-log?search=nothing-matches", headers=auth(token))
    assert empty.status_code == 200
    assert empty.json()["items"] == []
    assert empty.json()["total"] == 0


def test_user_filter(client, db):
    tenant_id = make_tenant(db)
    admin_id = _tenant_admin(db, tenant_id)
    anna = make_user(db, tenant_id, email="anna@northwind.test", full_name="Anna")
    ben = make_user(db, tenant_id, email="ben@northwind.test", full_name="Ben")
    platform_id = make_platform_admin(db)
    _insert_entry(db, tenant_id, anna, question="Anna asked")
    _insert_entry(db, tenant_id, ben, question="Ben asked")
    _insert_entry(db, tenant_id, platform_id, question="Platform asked")
    token = signin_as(db, client, admin_id)

    for user_id in (anna, ben, platform_id):
        body = client.get(
            f"/api/query-log?user_id={user_id}", headers=auth(token)
        ).json()
        assert [row["asked_by"]["id"] for row in body["items"]] == [str(user_id)]

    askers = client.get("/api/query-log", headers=auth(token)).json()["askers"]
    by_id = {asker["id"]: asker for asker in askers}
    assert str(platform_id) in by_id
    assert by_id[str(platform_id)]["role"] == "platform_admin"
    assert "(Platform Admin)" in by_id[str(platform_id)]["display_name"]


def test_verdict_and_result_filters(client, db):
    tenant_id = make_tenant(db)
    user_id = make_user(db, tenant_id)
    admin_id = _tenant_admin(db, tenant_id)
    cases = [
        ("confirmed", "succeeded"),
        ("rejected", "succeeded_after_retry"),
        ("no_answer", "failed"),
        ("kpi_matched", "succeeded"),
    ]
    for verdict, result in cases:
        _insert_entry(db, tenant_id, user_id, verdict=verdict, result=result)
    token = signin_as(db, client, admin_id)

    for verdict, result in cases:
        body = client.get(
            f"/api/query-log?verdict={verdict}", headers=auth(token)
        ).json()
        assert [row["verdict"] for row in body["items"]] == [verdict]

        body = client.get(
            f"/api/query-log?result={result}", headers=auth(token)
        ).json()
        assert set(row["result"] for row in body["items"]) == {result}

    both = client.get(
        "/api/query-log?verdict=confirmed&result=succeeded", headers=auth(token)
    ).json()
    assert [(row["verdict"], row["result"]) for row in both["items"]] == [
        ("confirmed", "succeeded")
    ]

    everything = client.get(
        "/api/query-log?verdict=all&result=all", headers=auth(token)
    ).json()
    assert everything["total"] == 4


def test_pagination_is_stable(client, db):
    tenant_id = make_tenant(db)
    user_id = make_user(db, tenant_id)
    admin_id = _tenant_admin(db, tenant_id)
    base = datetime(2026, 12, 1, 12, 0)
    entries = [
        _insert_entry(
            db, tenant_id, user_id, created_at=base + timedelta(seconds=i)
        )
        for i in range(60)
    ]
    token = signin_as(db, client, admin_id)

    first = client.get("/api/query-log", headers=auth(token)).json()
    second = client.get("/api/query-log?limit=50&offset=50", headers=auth(token)).json()

    assert len(first["items"]) == 50
    assert first["total"] == 60
    assert len(second["items"]) == 10
    assert second["total"] == 60
    ids = [row["id"] for row in first["items"] + second["items"]]
    assert len(set(ids)) == 60
    assert set(ids) == {str(entry) for entry in entries}

    capped = client.get("/api/query-log?limit=500", headers=auth(token)).json()
    assert capped["limit"] == 200
    assert len(capped["items"]) == 60


# 2. Detail


def test_detail_contains_every_audit_field(client, db):
    tenant_id = make_tenant(db)
    user_id = make_user(db, tenant_id)
    admin_id = _tenant_admin(db, tenant_id)
    question = "Which vendors delivered late?"
    entry_id = _insert_entry(
        db,
        tenant_id,
        user_id,
        question=question,
        verdict="confirmed",
        result="succeeded_after_retry",
        assumption_text="I treated a delivery as late after the promised date.",
        trimmed=True,
        period_days=730,
        retry_note="The first attempt failed, so the Query was run once more.",
        row_count=12,
        duration_ms=1200,
    )
    kpi_id = db.execute(
        text(
            """
            insert into kpis (tenant_id, name, grain, time_column, formula)
            values (:tenant_id, 'On-time delivery rate', 'monthly', 'month',
                    'delivered on time divided by all deliveries')
            returning id
            """
        ),
        {"tenant_id": tenant_id},
    ).scalar_one()
    kpi_entry = _insert_entry(
        db,
        tenant_id,
        user_id,
        question="On-time delivery rate",
        verdict="kpi_matched",
        kpi_id=kpi_id,
    )
    token = signin_as(db, client, admin_id)

    detail = client.get(f"/api/query-log/{entry_id}", headers=auth(token)).json()

    assert detail["question"] == question
    assert detail["asked_by"]["email"] == "user@northwind.test"
    assert detail["asked_by"]["role"] == "user"
    assert detail["row_count"] == 12
    assert detail["duration_ms"] == 1200
    assert detail["assumption_text"] == (
        "I treated a delivery as late after the promised date."
    )
    assert detail["verdict"] == "confirmed"
    assert detail["result"] == "succeeded_after_retry"
    assert detail["trimmed"] is True
    assert "730 days" in detail["trim_note"]
    assert detail["retry_note"] == (
        "The first attempt failed, so the Query was run once more."
    )
    assert detail["query_text"] == "select 1"
    assert detail["error"] is None
    assert detail["kpi_name"] is None
    assert [check["key"] for check in detail["checks"]] == [
        "read_only",
        "allowed_tables",
        "maximum_period",
        "row_limit",
    ]
    assert [check["label"] for check in detail["checks"]] == [
        "Read-only",
        "Allowed tables only",
        "Within the Maximum Period",
        "Row limit applied",
    ]

    kpi_detail = client.get(
        f"/api/query-log/{kpi_entry}", headers=auth(token)
    ).json()
    assert kpi_detail["kpi_name"] == "On-time delivery rate"


def test_failed_entry_shows_the_plain_error(client, db, settings, fake_connector):
    seeded = seed_pipeline(db, settings)
    admin_id = _tenant_admin(db, seeded.tenant.id)
    admin_token = signin_as(db, client, admin_id)
    user_token = signin_as(db, client, seeded.user.id)
    fake_connector._fail_runs = 2

    asked = client.post(
        f"/api/conversations/{seeded.conversation.id}/messages",
        json={"question": "Which vendors delivered late?"},
        headers=auth(user_token),
    )
    assert asked.status_code == 500

    entry_id = db.execute(
        text("select id from query_log where tenant_id = :tenant_id"),
        {"tenant_id": seeded.tenant.id},
    ).scalar_one()
    detail = client.get(
        f"/api/query-log/{entry_id}", headers=auth(admin_token)
    ).json()

    assert detail["result"] == "failed"
    assert detail["error"] == (
        "The Query could not run. Try asking again in a moment."
    )
    assert detail["retry_note"] == (
        "The first attempt failed and the automatic retry also failed."
    )
    assert "select" not in detail["error"].lower()
    assert "traceback" not in detail["error"].lower()


def test_platform_admin_entry_is_labelled(client, db):
    tenant_id = make_tenant(db)
    admin_id = _tenant_admin(db, tenant_id)
    platform_id = make_platform_admin(db)
    platform_entry = _insert_entry(db, tenant_id, platform_id)
    tenant_entry = _insert_entry(db, tenant_id, admin_id)
    token = signin_as(db, client, admin_id)

    platform_detail = client.get(
        f"/api/query-log/{platform_entry}", headers=auth(token)
    ).json()
    tenant_detail = client.get(
        f"/api/query-log/{tenant_entry}", headers=auth(token)
    ).json()

    assert platform_detail["asked_by"]["role"] == "platform_admin"
    assert "(Platform Admin)" in platform_detail["asked_by"]["display_name"]
    assert "(Platform Admin)" not in tenant_detail["asked_by"]["display_name"]


def test_detail_is_tenant_scoped(client, db):
    tenant_a = make_tenant(db, "Tenant A")
    tenant_b = make_tenant(db, "Tenant B")
    admin_a = _tenant_admin(db, tenant_a)
    user_b = make_user(db, tenant_b)
    entry_b = _insert_entry(db, tenant_b, user_b, question="Tenant B secret")
    token = signin_as(db, client, admin_a)

    response = client.get(f"/api/query-log/{entry_b}", headers=auth(token))

    assert response.status_code == 404
    assert "Tenant B secret" not in response.text


# 3. Read-only and permanence


def test_no_mutation_routes_exist(client, db):
    tenant_id = make_tenant(db)
    user_id = make_user(db, tenant_id)
    admin_id = _tenant_admin(db, tenant_id)
    entry_id = _insert_entry(db, tenant_id, user_id, question="Unchanged")
    token = signin_as(db, client, admin_id)

    for method in ("post", "patch", "delete"):
        assert getattr(client, method)(
            "/api/query-log", headers=auth(token)
        ).status_code == 405
        assert getattr(client, method)(
            f"/api/query-log/{entry_id}", headers=auth(token)
        ).status_code == 405

    question = db.execute(
        text("select question from query_log where id = :id"), {"id": entry_id}
    ).scalar_one()
    count = db.execute(text("select count(*) from query_log")).scalar_one()
    assert question == "Unchanged"
    assert count == 1


def test_entries_survive_conversation_deletion(client, db):
    tenant_id = make_tenant(db)
    user_id = make_user(db, tenant_id)
    admin_id = _tenant_admin(db, tenant_id)
    conversation_id = db.execute(
        text(
            """
            insert into conversations (tenant_id, user_id, title)
            values (:tenant_id, :user_id, 'A conversation')
            returning id
            """
        ),
        {"tenant_id": tenant_id, "user_id": user_id},
    ).scalar_one()
    db.commit()
    entry_id = _insert_entry(
        db,
        tenant_id,
        user_id,
        question="Which vendors delivered late?",
        conversation_id=conversation_id,
    )
    token = signin_as(db, client, admin_id)

    db.execute(
        text("delete from conversations where id = :id"), {"id": conversation_id}
    )
    db.commit()

    page = client.get("/api/query-log", headers=auth(token)).json()
    assert [row["id"] for row in page["items"]] == [str(entry_id)]

    detail = client.get(f"/api/query-log/{entry_id}", headers=auth(token)).json()
    assert detail["question"] == "Which vendors delivered late?"
    assert detail["query_text"] == "select 1"


def test_users_cannot_read_the_log(client, db):
    tenant_id = make_tenant(db)
    user_id = make_user(db, tenant_id)
    entry_id = _insert_entry(db, tenant_id, user_id)
    token = signin_as(db, client, user_id)

    assert client.get("/api/query-log", headers=auth(token)).status_code == 403
    assert (
        client.get(f"/api/query-log/{entry_id}", headers=auth(token)).status_code
        == 403
    )


def test_users_never_receive_query_text_anywhere(client, db, settings):
    seeded = seed_pipeline(db, settings)
    user_token = signin_as(db, client, seeded.user.id)
    admin_id = _tenant_admin(db, seeded.tenant.id)
    admin_token = signin_as(db, client, admin_id)

    asked = client.post(
        f"/api/conversations/{seeded.conversation.id}/messages",
        json={"question": "Which vendors delivered late?"},
        headers=auth(user_token),
    )
    assert asked.status_code == 200

    conversation = client.get(
        f"/api/conversations/{seeded.conversation.id}", headers=auth(user_token)
    )
    assert "select" not in conversation.text.lower()
    assert "fact_monthly_po" not in conversation.text.lower()
    assert "select" not in asked.text.lower()
    assert "fact_monthly_po" not in asked.text.lower()

    entry_id = db.execute(
        text("select id from query_log where tenant_id = :tenant_id"),
        {"tenant_id": seeded.tenant.id},
    ).scalar_one()
    detail = client.get(
        f"/api/query-log/{entry_id}", headers=auth(admin_token)
    ).json()
    assert "fact_monthly_po" in detail["query_text"]
    assert "select" in detail["query_text"].lower()