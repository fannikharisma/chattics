"""Semantic Layer tables through the HTTP seam."""

import json

from sqlalchemy import text

from tests.conftest import (
    auth,
    make_user,
    seed_connected_source,
    signin_as,
)

_FIXTURE = {
    "dim_vendor": {"vendor_id", "vendor_name", "country"},
    "fact_monthly_forecast": {"vendor_id", "month", "forecast_units"},
    "fact_monthly_po": {
        "vendor_id",
        "month",
        "po_units",
        "promised_date",
        "delivered_date",
    },
}

_NEW_STRUCTURE = {
    "tables": [
        {"name": "dim_vendor", "columns": ["vendor_id", "vendor_name", "country"]},
        {
            "name": "fact_monthly_forecast",
            "columns": ["vendor_id", "month", "forecast_units"],
        },
        {"name": "dim_country", "columns": ["country_code", "country_name"]},
    ]
}


def _admin_token(client, db, tenant) -> str:
    user_id = make_user(db, tenant, "tenant_admin", "maria@northwind.test")
    return signin_as(db, client, user_id)


def _get_tables(client, token) -> dict:
    response = client.get("/api/semantic/tables", headers=auth(token))
    assert response.status_code == 200, response.text
    return response.json()


def _counts(db, tenant):
    return (
        db.execute(
            text("select count(*) from sl_tables where tenant_id = :tenant_id"),
            {"tenant_id": tenant},
        ).scalar_one(),
        db.execute(
            text("select count(*) from sl_columns where tenant_id = :tenant_id"),
            {"tenant_id": tenant},
        ).scalar_one(),
    )


def test_first_list_imports_tables_and_columns(client, db):
    tenant = seed_connected_source(db)
    token = _admin_token(client, db, tenant)

    body = _get_tables(client, token)

    assert body["progress"] == {"described": 0, "total": 3}
    assert {table["name"]: table["column_count"] for table in body["tables"]} == {
        name: len(columns) for name, columns in _FIXTURE.items()
    }
    assert all(table["status"] == "needs_work" for table in body["tables"])
    assert all(table["meaning"] == "" for table in body["tables"])
    assert all(table["grain"] == "" for table in body["tables"])

    rows = db.execute(
        text("select column_name, meaning from sl_columns where tenant_id = :tenant_id"),
        {"tenant_id": tenant},
    ).all()
    assert {row.column_name for row in rows} == set().union(*_FIXTURE.values())
    assert all(row.meaning == "" for row in rows)


def test_import_is_idempotent(client, db):
    tenant = seed_connected_source(db)
    token = _admin_token(client, db, tenant)

    _get_tables(client, token)
    before = _counts(db, tenant)
    _get_tables(client, token)

    assert _counts(db, tenant) == before


def test_new_structure_table_is_added_but_nothing_is_deleted(client, db):
    tenant = seed_connected_source(db)
    token = _admin_token(client, db, tenant)
    _get_tables(client, token)

    # Arrange: pretend dim_vendor was already described (PUT arrives in step 2).
    db.execute(
        text(
            """
            update sl_tables
            set meaning = 'Vendors', grain = 'One row per vendor'
            where tenant_id = :tenant_id and table_name = 'dim_vendor'
            """
        ),
        {"tenant_id": tenant},
    )
    db.execute(
        text(
            """
            update sl_columns set meaning = 'Identifier'
            where tenant_id = :tenant_id and sl_table_id = (
                select id from sl_tables
                where tenant_id = :tenant_id and table_name = 'dim_vendor'
            )
            """
        ),
        {"tenant_id": tenant},
    )
    db.execute(
        text(
            """
            update data_sources set last_structure = cast(:structure as jsonb)
            where tenant_id = :tenant_id
            """
        ),
        {"tenant_id": tenant, "structure": json.dumps(_NEW_STRUCTURE)},
    )
    db.commit()

    body = _get_tables(client, token)
    by_name = {table["name"]: table for table in body["tables"]}

    assert by_name["dim_vendor"]["status"] == "described"
    assert by_name["dim_vendor"]["meaning"] == "Vendors"
    assert by_name["dim_country"]["status"] == "needs_work"
    assert "fact_monthly_po" in by_name  # removed from structure, kept in the layer
    assert by_name["fact_monthly_po"]["meaning"] == ""
    assert body["progress"] == {"described": 1, "total": 4}