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


def _list(client, token, search=None):
    params = {"search": search} if search else None
    return client.get("/api/datasets", params=params, headers=auth(token))


def _detail(client, token, dataset_id):
    return client.get(f"/api/datasets/{dataset_id}", headers=auth(token))


def _seed_chart(db, tenant, user, dataset_id, name, dashboards=()):
    chart_id = db.execute(
        text(
            """
            insert into charts (tenant_id, user_id, dataset_id, name, chart_config)
            values (:tenant_id, :user_id, :dataset_id, :name, '{}'::jsonb)
            returning id
            """
        ),
        {
            "tenant_id": tenant,
            "user_id": user,
            "dataset_id": dataset_id,
            "name": name,
        },
    ).scalar_one()
    for dashboard_name in dashboards:
        dashboard_id = db.execute(
            text(
                """
                select id from dashboards
                where tenant_id = :tenant_id and user_id = :user_id
                  and lower(name) = lower(:name)
                """
            ),
            {
                "tenant_id": tenant,
                "user_id": user,
                "name": dashboard_name,
            },
        ).scalar_one_or_none()
        if dashboard_id is None:
            dashboard_id = db.execute(
                text(
                    """
                    insert into dashboards (tenant_id, user_id, name)
                    values (:tenant_id, :user_id, :name)
                    returning id
                    """
                ),
                {
                    "tenant_id": tenant,
                    "user_id": user,
                    "name": dashboard_name,
                },
            ).scalar_one()
        db.execute(
            text(
                """
                insert into dashboard_items
                    (tenant_id, dashboard_id, chart_id, width)
                values (:tenant_id, :dashboard_id, :chart_id, 'half')
                """
            ),
            {
                "tenant_id": tenant,
                "dashboard_id": dashboard_id,
                "chart_id": chart_id,
            },
        )
    db.commit()
    return chart_id


def _save_second_user(client, db, seeded, save_name="Shared name"):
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
    saved = _save(
        client, colleague_token, asked.json()["message_id"], save_name
    )
    assert saved.status_code == 201, saved.text
    return colleague, colleague_token, saved.json()["id"]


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

def test_list_is_own_only_and_search_matches_name_or_question(
    client, db, settings
):
    seeded, token, answer = _answered(client, db, settings)
    assert _save(client, token, answer["message_id"], "Mine").status_code == 201
    _, colleague_token, _ = _save_second_user(
        client, db, seeded, save_name="Theirs"
    )

    mine = _list(client, token)
    assert mine.status_code == 200, mine.text
    assert [row["name"] for row in mine.json()] == ["Mine"]

    theirs = _list(client, colleague_token)
    assert [row["name"] for row in theirs.json()] == ["Theirs"]

    by_name = _list(client, token, "MIN")
    assert [row["name"] for row in by_name.json()] == ["Mine"]

    by_question = _list(client, token, "vendors delivered")
    assert [row["name"] for row in by_question.json()] == ["Mine"]

    assert _list(client, token, "nothing here").json() == []


def test_used_in_counts_and_chart_names(client, db, settings):
    seeded, token, answer = _answered(client, db, settings)
    used = _save(client, token, answer["message_id"], "Used")
    unused = _save(client, token, answer["message_id"], "Unused")
    assert used.status_code == 201 and unused.status_code == 201
    _seed_chart(
        db,
        seeded.tenant.id,
        seeded.user.id,
        UUID(used.json()["id"]),
        "Late deliveries",
        ["Procurement weekly"],
    )
    _seed_chart(
        db,
        seeded.tenant.id,
        seeded.user.id,
        UUID(used.json()["id"]),
        "Late vendors share",
        ["Procurement weekly", "Finance review"],
    )

    rows = _list(client, token).json()
    by_name = {row["name"]: row for row in rows}
    assert by_name["Used"]["used_in"] == 2
    assert by_name["Used"]["charts"] == [
        "Late deliveries",
        "Late vendors share",
    ]
    assert by_name["Unused"]["used_in"] == 0
    assert by_name["Unused"]["charts"] == []


def test_open_reruns_without_the_ai_or_a_query_log_row(
    client, db, settings, fake_ai, fake_connector
):
    seeded, token, answer = _answered(client, db, settings)
    saved = _save(client, token, answer["message_id"], "Late deliveries")
    assert saved.status_code == 201
    calls = len(fake_ai.answer_calls)
    logs = db.execute(
        text("select count(*) from query_log where tenant_id = :tenant"),
        {"tenant": seeded.tenant.id},
    ).scalar_one()
    runs = len(fake_connector.runs)

    response = _detail(client, token, saved.json()["id"])

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["name"] == "Late deliveries"
    assert body["question"] == _LATE
    assert body["row_count"] == len(body["rows"]) > 0
    assert "{{period_start}}" not in fake_connector.runs[-1]
    assert "{{period_end}}" not in fake_connector.runs[-1]
    assert "fact_monthly_po" in fake_connector.runs[-1]
    assert fake_connector.runs[-1].endswith("LIMIT 10000")
    assert len(fake_connector.runs) == runs + 1
    assert len(fake_ai.answer_calls) == calls
    assert (
        db.execute(
            text("select count(*) from query_log where tenant_id = :tenant"),
            {"tenant": seeded.tenant.id},
        ).scalar_one()
        == logs
    )


def test_relative_period_moves_forward(
    client, db, settings, fake_connector, monkeypatch
):
    first_day = date(2026, 1, 10)
    monkeypatch.setattr("app.routers.datasets._today", lambda: first_day)
    _, token, answer = _answered(client, db, settings)
    saved = _save(client, token, answer["message_id"], "Late deliveries")
    dataset_id = saved.json()["id"]

    assert _detail(client, token, dataset_id).status_code == 200
    first = _DATE_RANGE.search(fake_connector.runs[-1])
    assert first is not None
    assert (
        db.execute(
            text("select query_text from datasets where id = :id"),
            {"id": dataset_id},
        ).scalar_one()
        == fake_connector.runs[-1]
    )

    later = first_day + timedelta(days=30)
    monkeypatch.setattr("app.routers.datasets._today", lambda: later)
    assert _detail(client, token, dataset_id).status_code == 200
    second = _DATE_RANGE.search(fake_connector.runs[-1])
    assert second is not None
    assert (
        db.execute(
            text("select query_text from datasets where id = :id"),
            {"id": dataset_id},
        ).scalar_one()
        == fake_connector.runs[-1]
    )

    first_start, first_end = (
        date.fromisoformat(first.group(1)),
        date.fromisoformat(first.group(2)),
    )
    second_start, second_end = (
        date.fromisoformat(second.group(1)),
        date.fromisoformat(second.group(2)),
    )
    assert (first_end - first_start).days == 90
    assert (second_end - second_start).days == 90
    assert second_start - first_start == timedelta(days=30)
    assert second_end - first_end == timedelta(days=30)


def test_period_is_clamped_to_the_tenant_maximum(
    client, db, settings, fake_ai, fake_connector
):
    fake_ai.period_days = 365
    seeded, token, answer = _answered(client, db, settings)
    saved = _save(client, token, answer["message_id"], "Long period")
    db.execute(
        text(
            """
            insert into tenant_settings (tenant_id, maximum_period_days)
            values (:tenant, 180)
            on conflict (tenant_id) do update
            set maximum_period_days = 180
            """
        ),
        {"tenant": seeded.tenant.id},
    )
    db.commit()

    assert _detail(client, token, saved.json()["id"]).status_code == 200
    span = _DATE_RANGE.search(fake_connector.runs[-1])
    assert span is not None
    start = date.fromisoformat(span.group(1))
    end = date.fromisoformat(span.group(2))
    assert (end - start).days == 180


def test_broken_template_reports_the_table_plainly(client, db, settings):
    seeded, token, answer = _answered(client, db, settings)
    saved = _save(client, token, answer["message_id"], "Late deliveries")
    db.execute(
        text(
            "update data_sources set last_structure = '{\"tables\": []}'::jsonb "
            "where tenant_id = :tenant"
        ),
        {"tenant": seeded.tenant.id},
    )
    db.commit()

    response = _detail(client, token, saved.json()["id"])

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "dataset_unavailable"
    assert "fact_monthly_po" in error["message"]


def test_rename_rules(client, db, settings):
    _, token, answer = _answered(client, db, settings)
    first = _save(client, token, answer["message_id"], "First")
    second = _save(client, token, answer["message_id"], "Second")
    assert first.status_code == 201 and second.status_code == 201
    dataset_id = second.json()["id"]

    blank = client.patch(
        f"/api/datasets/{dataset_id}",
        json={"name": "  "},
        headers=auth(token),
    )
    assert blank.status_code == 400
    assert blank.json()["error"]["fields"]["name"]

    duplicate = client.patch(
        f"/api/datasets/{dataset_id}",
        json={"name": "FIRST"},
        headers=auth(token),
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "dataset_name_taken"

    renamed = client.patch(
        f"/api/datasets/{dataset_id}",
        json={"name": "Renamed"},
        headers=auth(token),
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["name"] == "Renamed"
    assert [row["name"] for row in _list(client, token).json()] == [
        "Renamed",
        "First",
    ]


def test_delete_blocked_while_used_names_charts_and_dashboards(
    client, db, settings
):
    seeded, token, answer = _answered(client, db, settings)
    saved = _save(client, token, answer["message_id"], "In use")
    dataset_id = UUID(saved.json()["id"])
    _seed_chart(
        db,
        seeded.tenant.id,
        seeded.user.id,
        dataset_id,
        "Late deliveries",
        ["Procurement weekly"],
    )

    response = client.delete(
        f"/api/datasets/{dataset_id}", headers=auth(token)
    )

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "dataset_in_use"
    assert "Late deliveries" in error["message"]
    assert "Procurement weekly" in error["message"]
    assert len(_datasets(db)) == 1


def test_delete_allowed_when_unused(client, db, settings):
    seeded, token, answer = _answered(client, db, settings)
    saved = _save(client, token, answer["message_id"], "Unused")
    dataset_id = UUID(saved.json()["id"])
    _, _, other_id = _save_second_user(client, db, seeded, "Still here")

    response = client.delete(
        f"/api/datasets/{dataset_id}", headers=auth(token)
    )

    assert response.status_code == 204
    assert [str(row["id"]) for row in _datasets(db)] == [other_id]


def test_another_users_dataset_is_invisible(client, db, settings):
    seeded, token, answer = _answered(client, db, settings)
    saved = _save(client, token, answer["message_id"], "Mine")
    _, colleague_token, _ = _save_second_user(client, db, seeded, "Theirs")
    dataset_id = saved.json()["id"]

    assert _detail(client, colleague_token, dataset_id).status_code == 404
    assert (
        client.patch(
            f"/api/datasets/{dataset_id}",
            json={"name": "Changed"},
            headers=auth(colleague_token),
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/api/datasets/{dataset_id}", headers=auth(colleague_token)
        ).status_code
        == 404
    )
    assert _datasets(db)[0]["name"] == "Mine"


def test_platform_admin_sees_only_their_own_datasets(client, db, settings):
    seeded, token, answer = _answered(client, db, settings)
    assert _save(client, token, answer["message_id"], "User save").status_code == 201

    admin = make_platform_admin(db)
    admin_token = signin_as(db, client, admin)
    set_selected_tenant(client, admin_token, seeded.tenant.id)
    conversation = client.post(
        "/api/conversations", headers=auth(admin_token)
    )
    assert conversation.status_code == 201, conversation.text
    asked = client.post(
        f"/api/conversations/{conversation.json()['id']}/messages",
        json={"question": _LATE},
        headers=auth(admin_token),
    )
    assert asked.status_code == 200, asked.text
    assert (
        _save(
            client,
            admin_token,
            asked.json()["message_id"],
            "Admin save",
        ).status_code
        == 201
    )

    assert [row["name"] for row in _list(client, admin_token).json()] == [
        "Admin save"
    ]


def test_another_tenants_dataset_is_invisible(client, db, settings):
    _, token, answer = _answered(client, db, settings)
    mine = _save(client, token, answer["message_id"], "Mine")
    assert mine.status_code == 201

    other = seed_pipeline(db, settings, name="Other Foods")
    other_token = signin_as(db, client, other.user.id)
    conversation = client.post(
        "/api/conversations", headers=auth(other_token)
    )
    asked = client.post(
        f"/api/conversations/{conversation.json()['id']}/messages",
        json={"question": _LATE},
        headers=auth(other_token),
    )
    theirs = _save(
        client, other_token, asked.json()["message_id"], "Theirs"
    )
    assert theirs.status_code == 201

    assert [row["name"] for row in _list(client, token).json()] == ["Mine"]
    other_id = theirs.json()["id"]
    assert _detail(client, token, other_id).status_code == 404
    assert (
        client.patch(
            f"/api/datasets/{other_id}",
            json={"name": "Changed"},
            headers=auth(token),
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/api/datasets/{other_id}", headers=auth(token)
        ).status_code
        == 404
    )
    assert (
        next(
            row
            for row in _datasets(db)
            if row["user_id"] == other.user.id
        )["name"]
        == "Theirs"
    )


def test_rerun_applies_the_row_cap(
    client, db, settings, fake_connector
):
    _, token, answer = _answered(client, db, settings)
    saved = _save(client, token, answer["message_id"], "Capped")
    assert saved.status_code == 201

    assert _detail(client, token, saved.json()["id"]).status_code == 200
    assert fake_connector.runs[-1].endswith("LIMIT 10000")
