"""Charts ticket 15: build, preview, suggest, delete and isolate a Chart."""

import re
from datetime import date, timedelta

from sqlalchemy import text

from tests.conftest import (
    auth,
    make_user,
    seed_pipeline,
    signin_as,
)

_LATE = "which vendors delivered late?"
_VENDORS = "list all vendors"
_DATE_RANGE = re.compile(
    r"between '([0-9-]{10})' and '([0-9-]{10})'", re.IGNORECASE
)


def _ask(client, token, conversation_id, question):
    response = client.post(
        f"/api/conversations/{conversation_id}/messages",
        json={"question": question},
        headers=auth(token),
    )
    assert response.status_code == 200, response.text
    return response.json()


def _save_dataset(client, token, message_id, name):
    response = client.post(
        "/api/datasets",
        json={"message_id": message_id, "name": name},
        headers=auth(token),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _seeded(client, db, settings):
    seeded = seed_pipeline(db, settings)
    token = signin_as(db, client, seeded.user.id)
    late = _ask(client, token, seeded.conversation.id, _LATE)
    late_dataset = _save_dataset(client, token, late["message_id"], "Late deliveries")
    return seeded, token, late, late_dataset


def _chart(client, token, dataset_id, name="Late by vendor", config=None):
    return client.post(
        "/api/charts",
        json={
            "dataset_id": dataset_id,
            "name": name,
            "config": config
            or {"type": "bar", "x": "vendor_id", "y": "po_units"},
        },
        headers=auth(token),
    )


def _charts(db):
    return db.execute(
        text(
            "select id, tenant_id, user_id, dataset_id, name, chart_config "
            "from charts order by created_at, id"
        )
    ).mappings().all()


def _add_dashboard(db, tenant, user, chart_id, name):
    dashboard_id = db.execute(
        text(
            "select id from dashboards "
            "where tenant_id = :tenant and user_id = :user "
            "and lower(name) = lower(:name)"
        ),
        {"tenant": tenant, "user": user, "name": name},
    ).scalar_one_or_none()
    if dashboard_id is None:
        dashboard_id = db.execute(
            text(
                "insert into dashboards (tenant_id, user_id, name) "
                "values (:tenant, :user, :name) returning id"
            ),
            {"tenant": tenant, "user": user, "name": name},
        ).scalar_one()
    db.execute(
        text(
            "insert into dashboard_items "
            "(tenant_id, dashboard_id, chart_id, width) "
            "values (:tenant, :dashboard, :chart, 'half')"
        ),
        {"tenant": tenant, "dashboard": dashboard_id, "chart": chart_id},
    )
    db.commit()


def test_create_chart_on_own_dataset(client, db, settings):
    _, token, _, dataset = _seeded(client, db, settings)

    response = _chart(client, token, dataset["id"])

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["name"] == "Late by vendor"
    assert body["config"] == {"type": "bar", "x": "vendor_id", "y": "po_units"}
    assert body["dataset_name"] == "Late deliveries"
    gallery = client.get("/api/charts", headers=auth(token))
    assert gallery.status_code == 200, gallery.text
    assert gallery.json()[0]["name"] == "Late by vendor"
    assert gallery.json()[0]["type"] == "bar"
    assert "config" not in gallery.json()[0]


def test_cannot_use_someone_elses_dataset(client, db, settings):
    seeded, token, late, _ = _seeded(client, db, settings)
    colleague = make_user(
        db, seeded.tenant.id, "user", "colleague@northwind.test"
    )
    colleague_token = signin_as(db, client, colleague)
    conversation = client.post(
        "/api/conversations", headers=auth(colleague_token)
    )
    theirs = _ask(
        client, colleague_token, conversation.json()["id"], _LATE
    )
    their_dataset = _save_dataset(
        client, colleague_token, theirs["message_id"], "Theirs"
    )

    response = _chart(client, token, their_dataset["id"])

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
    assert _charts(db) == []


def test_title_is_required_and_unique_per_user(client, db, settings):
    seeded, token, late, dataset = _seeded(client, db, settings)

    blank = _chart(client, token, dataset["id"], name="  ")
    assert blank.status_code == 400
    assert blank.json()["error"]["fields"]["name"]

    assert _chart(client, token, dataset["id"]).status_code == 201
    duplicate = _chart(client, token, dataset["id"], name="LATE BY VENDOR")
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "chart_name_taken"
    assert len(_charts(db)) == 1

    colleague = make_user(
        db, seeded.tenant.id, "user", "colleague@northwind.test"
    )
    colleague_token = signin_as(db, client, colleague)
    conversation = client.post(
        "/api/conversations", headers=auth(colleague_token)
    )
    theirs = _ask(
        client, colleague_token, conversation.json()["id"], _LATE
    )
    their_dataset = _save_dataset(
        client, colleague_token, theirs["message_id"], "Theirs"
    )
    allowed = _chart(
        client, colleague_token, their_dataset["id"], name="Late by vendor"
    )
    assert allowed.status_code == 201, allowed.text
    assert len(_charts(db)) == 2


def test_config_columns_must_exist_in_the_dataset(client, db, settings):
    _, token, _, dataset = _seeded(client, db, settings)

    unknown = _chart(
        client,
        token,
        dataset["id"],
        config={"type": "bar", "x": "nope", "y": "po_units"},
    )
    assert unknown.status_code == 400
    assert unknown.json()["error"]["code"] == "invalid_chart_config"
    assert "nope" in unknown.json()["error"]["message"]

    missing_y = _chart(
        client, token, dataset["id"], config={"type": "bar", "x": "vendor_id"}
    )
    assert missing_y.status_code == 400

    pie = _chart(
        client, token, dataset["id"], config={"type": "pie", "slices": "vendor_id"}
    )
    assert pie.status_code == 400

    single = _chart(client, token, dataset["id"], config={"type": "single_number"})
    assert single.status_code == 400

    assert _charts(db) == []


def test_changing_dataset_resets_config_and_may_rename(client, db, settings):
    seeded, token, _, late_dataset = _seeded(client, db, settings)
    vendors = _ask(client, token, seeded.conversation.id, _VENDORS)
    vendor_dataset = _save_dataset(
        client, token, vendors["message_id"], "Vendors"
    )
    created = _chart(client, token, late_dataset["id"], name="Late deliveries")
    assert created.status_code == 201, created.text

    response = client.put(
        f"/api/charts/{created.json()['id']}",
        json={"dataset_id": vendor_dataset["id"]},
        headers=auth(token),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["name"] == "Vendors"
    assert body["config"].get("y") != "po_units"
    assert body["config"]["type"] in ("bar", "line", "pie", "single_number")


def test_chart_data_reruns_the_dataset_without_the_ai(
    client, db, settings, fake_ai, fake_connector
):
    seeded, token, _, dataset = _seeded(client, db, settings)
    created = _chart(client, token, dataset["id"])
    assert created.status_code == 201, created.text
    calls = len(fake_ai.answer_calls)
    suggestions = len(fake_ai.suggest_calls)
    logs = db.execute(
        text("select count(*) from query_log where tenant_id = :tenant"),
        {"tenant": seeded.tenant.id},
    ).scalar_one()

    response = client.get(
        f"/api/charts/{created.json()['id']}/data", headers=auth(token)
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["dataset_name"] == "Late deliveries"
    assert body["period_days"] == 90
    assert len(body["rows"]) > 0
    assert len(fake_ai.answer_calls) == calls
    assert len(fake_ai.suggest_calls) == suggestions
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
    monkeypatch.setattr("app.routers.charts._today", lambda: first_day)
    _, token, _, dataset = _seeded(client, db, settings)
    created = _chart(client, token, dataset["id"])
    chart_id = created.json()["id"]

    assert (
        client.get(f"/api/charts/{chart_id}/data", headers=auth(token)).status_code
        == 200
    )
    first = _DATE_RANGE.search(fake_connector.runs[-1])
    assert first is not None

    later = first_day + timedelta(days=30)
    monkeypatch.setattr("app.routers.charts._today", lambda: later)
    assert (
        client.get(f"/api/charts/{chart_id}/data", headers=auth(token)).status_code
        == 200
    )
    second = _DATE_RANGE.search(fake_connector.runs[-1])
    assert second is not None
    assert date.fromisoformat(second.group(1)) - date.fromisoformat(
        first.group(1)
    ) == timedelta(days=30)


def test_broken_dataset_reports_plainly(client, db, settings):
    seeded, token, _, dataset = _seeded(client, db, settings)
    created = _chart(client, token, dataset["id"])
    db.execute(
        text(
            "update data_sources set last_structure = '{\"tables\": []}'::jsonb "
            "where tenant_id = :tenant"
        ),
        {"tenant": seeded.tenant.id},
    )
    db.commit()

    response = client.get(
        f"/api/charts/{created.json()['id']}/data", headers=auth(token)
    )

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "dataset_unavailable"
    assert "fact_monthly_po" in error["message"]


def test_delete_removes_dashboard_items_and_keeps_dataset(client, db, settings):
    seeded, token, _, dataset = _seeded(client, db, settings)
    created = _chart(client, token, dataset["id"])
    assert created.status_code == 201, created.text
    chart_id = created.json()["id"]
    _add_dashboard(
        db, seeded.tenant.id, seeded.user.id, chart_id, "Procurement weekly"
    )
    _add_dashboard(
        db, seeded.tenant.id, seeded.user.id, chart_id, "Finance review"
    )

    response = client.delete(f"/api/charts/{chart_id}", headers=auth(token))

    assert response.status_code == 200, response.text
    assert response.json()["removed_from"] == [
        "Finance review",
        "Procurement weekly",
    ]
    assert _charts(db) == []
    assert (
        db.execute(
            text("select count(*) from dashboard_items where chart_id = :chart"),
            {"chart": chart_id},
        ).scalar_one()
        == 0
    )
    assert (
        db.execute(
            text("select count(*) from datasets where id = :id"),
            {"id": dataset["id"]},
        ).scalar_one()
        == 1
    )


def test_delete_without_dashboards_succeeds_silently(client, db, settings):
    _, token, _, dataset = _seeded(client, db, settings)
    created = _chart(client, token, dataset["id"])

    response = client.delete(
        f"/api/charts/{created.json()['id']}", headers=auth(token)
    )

    assert response.status_code == 200
    assert response.json()["removed_from"] == []


def test_suggestion_uses_columns_without_rows(client, db, settings, fake_ai):
    _, token, _, dataset = _seeded(client, db, settings)

    response = client.post(
        "/api/charts/suggest",
        json={"dataset_id": dataset["id"]},
        headers=auth(token),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["type"] in ("bar", "line", "pie", "single_number")
    assert body["reason"]
    assert body["config"]["type"] == body["type"]
    briefing = fake_ai.suggest_calls[-1]
    assert briefing["dataset"] == "Late deliveries"
    assert briefing["columns"][:2] == ["vendor_id", "month"]
    assert briefing["period_days"] == 90
    assert "Northwind Traders" not in str(briefing)


def test_suggestion_falls_back_when_the_ai_fails(
    client, db, settings, fake_ai
):
    _, token, _, dataset = _seeded(client, db, settings)
    fake_ai.suggest_failure = True

    response = client.post(
        "/api/charts/suggest",
        json={"dataset_id": dataset["id"]},
        headers=auth(token),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["reason"] == "Suggested from the columns."
    assert body["config"]["type"] == "line"


def test_another_users_chart_is_invisible(client, db, settings):
    seeded, token, _, dataset = _seeded(client, db, settings)
    created = _chart(client, token, dataset["id"])
    chart_id = created.json()["id"]
    colleague = make_user(
        db, seeded.tenant.id, "user", "colleague@northwind.test"
    )
    colleague_token = signin_as(db, client, colleague)

    assert (
        client.get(f"/api/charts/{chart_id}", headers=auth(colleague_token)).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/charts/{chart_id}/data", headers=auth(colleague_token)
        ).status_code
        == 404
    )
    assert (
        client.put(
            f"/api/charts/{chart_id}",
            json={"name": "Changed"},
            headers=auth(colleague_token),
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/api/charts/{chart_id}", headers=auth(colleague_token)
        ).status_code
        == 404
    )
    assert _charts(db)[0]["name"] == "Late by vendor"


def test_gallery_lists_only_own_charts(client, db, settings):
    seeded, token, late, dataset = _seeded(client, db, settings)
    assert _chart(client, token, dataset["id"], name="Mine").status_code == 201
    colleague = make_user(
        db, seeded.tenant.id, "user", "colleague@northwind.test"
    )
    colleague_token = signin_as(db, client, colleague)
    conversation = client.post(
        "/api/conversations", headers=auth(colleague_token)
    )
    theirs = _ask(
        client, colleague_token, conversation.json()["id"], _LATE
    )
    their_dataset = _save_dataset(
        client, colleague_token, theirs["message_id"], "Theirs"
    )
    assert (
        _chart(
            client, colleague_token, their_dataset["id"], name="Theirs"
        ).status_code
        == 201
    )

    mine = client.get("/api/charts", headers=auth(token)).json()
    theirs = client.get("/api/charts", headers=auth(colleague_token)).json()

    assert [row["name"] for row in mine] == ["Mine"]
    assert [row["name"] for row in theirs] == ["Theirs"]


def test_semantic_layer_edit_does_not_change_a_saved_chart(
    client, db, settings, fake_ai
):
    seeded, token, _, dataset = _seeded(client, db, settings)
    created = _chart(client, token, dataset["id"])
    chart_id = created.json()["id"]
    before = client.get(f"/api/charts/{chart_id}/data", headers=auth(token))
    assert before.status_code == 200, before.text
    calls = len(fake_ai.answer_calls)

    table_id = db.execute(
        text(
            "insert into sl_tables (tenant_id, table_name, meaning, grain, status) "
            "values (:tenant, 'fact_monthly_po', 'Old meaning', 'month', "
            "'described') "
            "on conflict (tenant_id, table_name) do update "
            "set meaning = excluded.meaning, grain = excluded.grain returning id"
        ),
        {"tenant": seeded.tenant.id},
    ).scalar_one()
    db.execute(
        text(
            "insert into sl_columns "
            "(tenant_id, sl_table_id, column_name, meaning) "
            "values (:tenant, :table, 'po_units', 'Changed meaning') "
            "on conflict (sl_table_id, column_name) do update "
            "set meaning = excluded.meaning"
        ),
        {"tenant": seeded.tenant.id, "table": table_id},
    )
    db.commit()

    after = client.get(f"/api/charts/{chart_id}/data", headers=auth(token))

    assert after.status_code == 200, after.text
    assert after.json()["columns"] == before.json()["columns"]
    assert after.json()["rows"] == before.json()["rows"]
    assert len(fake_ai.answer_calls) == calls
