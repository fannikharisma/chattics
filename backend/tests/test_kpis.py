"""KPIs (ticket 09) through the HTTP seam.

Every test drives the real endpoints and asserts on the response and on the
database. Columns are imported once per Tenant through ``GET /semantic/tables``
so an input can point at a real ``sl_columns`` row.
"""

import uuid

import pytest
from sqlalchemy import text

from app.briefing import AI_SEES_NO_ROWS
from tests.conftest import (
    auth,
    make_platform_admin,
    make_user,
    seed_connected_source,
    seed_pipeline,
    signin_as,
)

_KPIS = "/api/semantic/kpis"
_LATE = "which vendors delivered late?"


def _admin_token(client, db, tenant, email="maria@northwind.test") -> str:
    return signin_as(db, client, make_user(db, tenant, "tenant_admin", email))


def _import_sources(client, db, tenant, token) -> dict[str, uuid.UUID]:
    """Import the fake structure, then map ``table.column`` to its id."""
    response = client.get("/api/semantic/tables", headers=auth(token))
    assert response.status_code == 200, response.text
    sources: dict[str, str] = {}
    rows = db.execute(
        text(
            """
            select t.table_name, c.column_name, c.id
            from sl_columns c
            join sl_tables t
              on t.tenant_id = c.tenant_id
             and t.id = c.sl_table_id
            where c.tenant_id = :tenant_id
            """
        ),
        {"tenant_id": tenant},
    ).mappings()
    for row in rows:
        sources[f"{row['table_name']}.{row['column_name']}"] = str(row["id"])
        sources.setdefault(row["column_name"], str(row["id"]))
    return sources


def _setup(client, db, name="Northwind Foods", email="maria@northwind.test"):
    tenant = seed_connected_source(db, name)
    token = _admin_token(client, db, tenant, email)
    return tenant, token, _import_sources(client, db, tenant, token)


def _payload(sources, **overrides) -> dict:
    body = {
        "name": "Forecast accuracy",
        "also_called": "Forecast hit rate",
        "description": "How close the forecast was to what happened.",
        "grain": "month",
        "time_column": "month",
        "formula": "100 minus the forecast error",
        "default_period_days": 30,
        "unit": "%",
        "inputs": [
            {
                "source_type": "column",
                "source_ref": sources["fact_monthly_forecast.forecast_units"],
                "label": "Forecast units",
            },
            {
                "source_type": "column",
                "source_ref": sources["fact_monthly_po.po_units"],
                "label": "Actual units",
            },
        ],
        "rules": ["A missing forecast counts as 0."],
    }
    body.update(overrides)
    return body


def _uses(sources, kpi_id, **overrides) -> dict:
    body = _payload(sources, **overrides)
    body["inputs"] = [
        {"source_type": "kpi", "source_ref": kpi_id, "label": "The base KPI"}
    ]
    return body


def _create(client, token, body):
    return client.post(_KPIS, json=body, headers=auth(token))


def _created(client, token, body) -> dict:
    response = _create(client, token, body)
    assert response.status_code == 201, response.text
    return response.json()


def _get(client, token, kpi_id):
    return client.get(f"{_KPIS}/{kpi_id}", headers=auth(token))


def _put(client, token, kpi_id, body):
    return client.put(f"{_KPIS}/{kpi_id}", json=body, headers=auth(token))


def _delete(client, token, kpi_id):
    return client.delete(f"{_KPIS}/{kpi_id}", headers=auth(token))


def _count(db, sql, **params) -> int:
    return db.execute(text(sql), params).scalar_one()


def _ask(client, token, conversation_id):
    return client.post(
        f"/api/conversations/{conversation_id}/messages",
        json={"question": _LATE},
        headers=auth(token),
    )


# 1. Create and read


def test_valid_kpi_is_created_with_inputs_and_rules(client, db):
    _, token, sources = _setup(client, db)

    body = _created(client, token, _payload(sources))

    assert body["name"] == "Forecast accuracy"
    assert [item["label"] for item in body["inputs"]] == [
        "Forecast units",
        "Actual units",
    ]
    assert body["rules"] == ["A missing forecast counts as 0."]
    reading = body["ai_reading"]
    assert "Name: Forecast accuracy" in reading
    assert "Formula: 100 minus the forecast error" in reading
    assert "Compare at: Month" in reading
    assert "Time column: month" in reading
    assert "Default period: 30 days" in reading
    assert "Unit: %" in reading
    assert "Input: Forecast units ← forecast_units" in reading
    assert "Input: Actual units ← po_units" in reading
    assert "Rule: A missing forecast counts as 0." in reading


def test_saved_kpi_appears_in_the_list_with_reading(client, db):
    _, token, sources = _setup(client, db)
    detail = _created(client, token, _payload(sources))

    listed = client.get(_KPIS, headers=auth(token))

    assert listed.status_code == 200, listed.text
    entries = listed.json()
    assert len(entries) == 1
    assert entries[0]["id"] == detail["id"]
    assert entries[0]["input_count"] == 2
    assert entries[0]["ai_reading"] == detail["ai_reading"]


def test_kpi_reading_states_the_ai_sees_no_rows(client, db):
    _, token, sources = _setup(client, db)
    kpi = _created(client, token, _payload(sources))

    reading = client.get(
        f"{_KPIS}/{kpi['id']}/reading", headers=auth(token)
    )

    assert reading.status_code == 200, reading.text
    assert AI_SEES_NO_ROWS in reading.json()["text"]


# 2. Structural validation


def test_duplicate_name_is_rejected(client, db):
    tenant, token, sources = _setup(client, db)
    _created(client, token, _payload(sources))

    response = _create(
        client, token, _payload(sources, name="FORECAST ACCURACY")
    )

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "duplicate_kpi_name"
    assert "name" in error["fields"]
    assert (
        _count(
            db,
            "select count(*) from kpis where tenant_id = :t",
            t=tenant,
        )
        == 1
    )


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"name": ""}, "name"),
        ({"grain": ""}, "grain"),
        ({"formula": ""}, "formula"),
        ({"time_column": ""}, "time_column"),
        ({"inputs": []}, "inputs"),
    ],
)
def test_missing_required_fields_are_rejected(client, db, overrides, field):
    tenant, token, sources = _setup(client, db)

    response = _create(client, token, _payload(sources, **overrides))

    assert response.status_code == 422
    assert field in response.json()["error"]["fields"]
    assert (
        _count(
            db,
            "select count(*) from kpis where tenant_id = :t",
            t=tenant,
        )
        == 0
    )


def test_missing_input_source_is_rejected(client, db):
    tenant, token, sources = _setup(client, db)
    missing = {
        "source_type": "column",
        "source_ref": str(uuid.uuid4()),
        "label": "Nothing",
    }

    response = _create(
        client, token, _payload(sources, inputs=[missing])
    )

    assert response.status_code == 422
    assert "inputs" in response.json()["error"]["fields"]
    assert (
        _count(
            db,
            "select count(*) from kpis where tenant_id = :t",
            t=tenant,
        )
        == 0
    )


def test_input_from_another_tenant_is_rejected(client, db):
    _, token, _ = _setup(client, db)
    _, other_token, other_sources = _setup(
        client, db, "Other Foods", "maria@other.test"
    )
    other_column = {
        "source_type": "column",
        "source_ref": other_sources["fact_monthly_po.po_units"],
        "label": "Not mine",
    }

    response = _create(
        client, token, _payload(other_sources, inputs=[other_column])
    )

    assert response.status_code == 422
    assert "inputs" in response.json()["error"]["fields"]
    assert "Other Foods" not in response.text


def test_direct_self_reference_is_rejected(client, db):
    _, token, sources = _setup(client, db)
    kpi = _created(client, token, _payload(sources))

    response = _put(client, token, kpi["id"], _uses(sources, kpi["id"]))

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "self_reference"


def test_transitive_cycle_is_rejected(client, db):
    _, token, sources = _setup(client, db)
    base = _created(client, token, _payload(sources, name="Base KPI"))
    second = _created(
        client, token, _uses(sources, base["id"], name="Second KPI")
    )

    response = _put(
        client, token, base["id"], _uses(sources, second["id"], name="Base KPI")
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "kpi_cycle"


def test_finer_grain_than_a_used_kpi_is_rejected(client, db):
    _, token, sources = _setup(client, db)
    base = _created(client, token, _payload(sources, name="Monthly base"))

    response = _create(
        client,
        token,
        _uses(sources, base["id"], name="Daily child", grain="day"),
    )

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "grain_too_fine"
    assert "Monthly base" in error["message"]
    assert "grain" in error["fields"]


def test_same_or_coarser_grain_is_allowed(client, db):
    _, token, sources = _setup(client, db)
    base = _created(client, token, _payload(sources, name="Monthly base"))

    same = _create(
        client,
        token,
        _uses(sources, base["id"], name="Monthly child", grain="month"),
    )
    coarser = _create(
        client,
        token,
        _uses(sources, base["id"], name="Yearly child", grain="year"),
    )

    assert same.status_code == 201, same.text
    assert coarser.status_code == 201, coarser.text


def test_default_period_above_maximum_is_rejected(client, db):
    _, token, sources = _setup(client, db)

    response = _create(
        client, token, _payload(sources, default_period_days=1825)
    )

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "default_period_too_long"
    assert "default_period_days" in error["fields"]


def test_validation_failure_stores_nothing(client, db):
    _, token, sources = _setup(client, db)
    original = _created(client, token, _payload(sources))
    _created(client, token, _payload(sources, name="Other KPI"))

    failed = _put(
        client, token, original["id"], _payload(sources, name="Other KPI")
    )

    assert failed.status_code in (409, 422)
    after = _get(client, token, original["id"]).json()
    assert after["name"] == "Forecast accuracy"
    assert after["input_count"] == 2
    assert after["rules"] == ["A missing forecast counts as 0."]
    assert (
        _count(
            db,
            "select count(*) from kpi_inputs where kpi_id = :id",
            id=original["id"],
        )
        == 2
    )
    assert (
        _count(
            db,
            "select count(*) from kpi_rules where kpi_id = :id",
            id=original["id"],
        )
        == 1
    )


# 3. Update and dependencies


def test_rename_updates_dependent_readings(client, db):
    _, token, sources = _setup(client, db)
    base = _created(client, token, _payload(sources, name="Forecast accuracy"))
    child = _created(
        client, token, _uses(sources, base["id"], name="Forecast gap")
    )

    renamed = _put(
        client,
        token,
        base["id"],
        _payload(sources, name="Forecast precision"),
    )

    assert renamed.status_code == 200, renamed.text
    reading = _get(client, token, child["id"]).json()["ai_reading"]
    assert "Forecast precision" in reading
    assert "Forecast accuracy" not in reading


def test_update_replaces_inputs_and_rules(client, db):
    _, token, sources = _setup(client, db)
    kpi = _created(
        client,
        token,
        _payload(
            sources,
            inputs=[
                {
                    "source_type": "column",
                    "source_ref": sources["fact_monthly_po.po_units"],
                    "label": "Old input",
                },
                {
                    "source_type": "column",
                    "source_ref": sources["fact_monthly_forecast.forecast_units"],
                    "label": "Second old input",
                },
            ],
            rules=["Old rule.", "Second old rule."],
        ),
    )

    updated = _put(
        client,
        token,
        kpi["id"],
        _payload(
            sources,
            inputs=[
                {
                    "source_type": "column",
                    "source_ref": sources["fact_monthly_po.delivered_date"],
                    "label": "New input",
                }
            ],
            rules=["New rule."],
        ),
    )

    assert updated.status_code == 200, updated.text
    assert updated.json()["input_count"] == 1
    assert [item["label"] for item in updated.json()["inputs"]] == ["New input"]
    assert updated.json()["rules"] == ["New rule."]
    assert (
        _count(
            db,
            "select count(*) from kpi_inputs where kpi_id = :id",
            id=kpi["id"],
        )
        == 1
    )
    assert (
        _count(
            db,
            "select count(*) from kpi_rules where kpi_id = :id",
            id=kpi["id"],
        )
        == 1
    )


def test_delete_blocked_while_used(client, db):
    _, token, sources = _setup(client, db)
    base = _created(client, token, _payload(sources, name="Forecast accuracy"))
    _created(client, token, _uses(sources, base["id"], name="Forecast gap"))

    response = _delete(client, token, base["id"])

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "kpi_in_use"
    assert "Forecast gap" in error["message"]
    assert _get(client, token, base["id"]).status_code == 200


def test_delete_unused_kpi_succeeds(client, db):
    tenant, token, sources = _setup(client, db)
    kpi = _created(client, token, _payload(sources))
    admin_id = make_user(db, tenant, "tenant_admin", "maria@northwind.test")
    dataset_id = db.execute(
        text(
            """
            insert into datasets
                (tenant_id, user_id, name, question, query_template,
                 period_days, query_text)
            values
                (:tenant_id, :user_id, 'Saved result', 'Saved result',
                 'select 1', 90, 'select 1')
            returning id
            """
        ),
        {"tenant_id": tenant, "user_id": admin_id},
    ).scalar_one()
    db.execute(
        text(
            """
            insert into charts (tenant_id, user_id, dataset_id, name, chart_config)
            values (:tenant_id, :user_id, :dataset_id, 'Saved chart', '{}'::jsonb)
            """
        ),
        {"tenant_id": tenant, "user_id": admin_id, "dataset_id": dataset_id},
    )
    db.commit()

    response = _delete(client, token, kpi["id"])

    assert response.status_code == 204
    assert _get(client, token, kpi["id"]).status_code == 404
    assert (
        _count(
            db,
            "select count(*) from kpi_inputs where kpi_id = :id",
            id=kpi["id"],
        )
        == 0
    )
    assert (
        _count(
            db,
            "select count(*) from kpi_rules where kpi_id = :id",
            id=kpi["id"],
        )
        == 0
    )
    assert (
        _count(
            db,
            "select count(*) from datasets where tenant_id = :t",
            t=tenant,
        )
        == 1
    )
    assert (
        _count(
            db,
            "select count(*) from charts where tenant_id = :t",
            t=tenant,
        )
        == 1
    )


# 4. Availability to Questions


def _insert_kpi(db, tenant, name) -> uuid.UUID:
    kpi_id = db.execute(
        text(
            """
            insert into kpis
                (tenant_id, name, grain, time_column, formula, unit,
                 default_period_days)
            values (:tenant_id, :name, 'month', 'month', 'plain formula', '%', 365)
            returning id
            """
        ),
        {"tenant_id": tenant, "name": name},
    ).scalar_one()
    db.commit()
    return kpi_id


def test_saved_kpi_is_in_the_next_briefing(client, db, settings, fake_ai):
    seeded = seed_pipeline(db, settings)
    admin = _admin_token(client, db, seeded.tenant.id)
    sources = _import_sources(client, db, seeded.tenant.id, admin)
    kpi = _created(client, admin, _payload(sources))
    token = signin_as(db, client, seeded.user.id)

    response = _ask(client, token, seeded.conversation.id)

    assert response.status_code == 200, response.text
    briefing = fake_ai.answer_calls[-1]
    readings = [item["ai_reading"] for item in briefing["kpis"]]
    assert kpi["ai_reading"] in readings


def test_deleted_kpi_is_not_in_the_next_briefing(client, db, settings, fake_ai):
    seeded = seed_pipeline(db, settings)
    admin = _admin_token(client, db, seeded.tenant.id)
    sources = _import_sources(client, db, seeded.tenant.id, admin)
    kpi = _created(client, admin, _payload(sources))
    assert _delete(client, admin, kpi["id"]).status_code == 204
    token = signin_as(db, client, seeded.user.id)

    response = _ask(client, token, seeded.conversation.id)

    assert response.status_code == 200, response.text
    briefing = fake_ai.answer_calls[-1]
    assert briefing["kpis"] == []


def test_kpi_from_another_tenant_is_not_in_the_briefing(
    client, db, settings, fake_ai
):
    seeded = seed_pipeline(db, settings)
    other = seed_connected_source(db, "Other Foods")
    _insert_kpi(db, other, "Other Foods KPI")
    admin = _admin_token(client, db, seeded.tenant.id)
    sources = _import_sources(client, db, seeded.tenant.id, admin)
    _created(client, admin, _payload(sources, name="Our KPI"))
    token = signin_as(db, client, seeded.user.id)

    response = _ask(client, token, seeded.conversation.id)

    assert response.status_code == 200, response.text
    names = [item["name"] for item in fake_ai.answer_calls[-1]["kpis"]]
    assert names == ["Our KPI"]


# 5. Isolation and permissions


def test_another_tenants_kpi_is_invisible(client, db):
    _, token, sources = _setup(client, db)
    other_tenant, other_token, other_sources = _setup(
        client, db, "Other Foods", "maria@other.test"
    )
    other = _created(
        client, other_token, _payload(other_sources, name="Other KPI")
    )

    assert _get(client, token, other["id"]).status_code == 404
    assert _put(
        client,
        token,
        other["id"],
        _payload(sources, name="Stolen"),
    ).status_code == 404
    assert _delete(client, token, other["id"]).status_code == 404

    still_there = _get(client, other_token, other["id"])
    assert still_there.status_code == 200
    assert still_there.json()["name"] == "Other KPI"


def test_only_tenant_admin_can_manage_kpis(client, db):
    tenant, _, sources = _setup(client, db)
    user_id = make_user(db, tenant, "user", "user@northwind.test")
    user_token = signin_as(db, client, user_id)

    assert client.get(_KPIS, headers=auth(user_token)).status_code == 403
    assert (
        _create(client, user_token, _payload(sources)).status_code == 403
    )

    platform_id = make_platform_admin(db)
    platform_token = signin_as(db, client, platform_id)
    assert client.get(_KPIS, headers=auth(platform_token)).status_code == 409
