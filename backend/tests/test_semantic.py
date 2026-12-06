"""Semantic Layer tables through the HTTP seam."""

import json
import uuid

from sqlalchemy import text

from tests.conftest import (
    auth,
    make_platform_admin,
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


def _admin_token(client, db, tenant, email="maria@northwind.test") -> str:
    user_id = make_user(db, tenant, "tenant_admin", email)
    return signin_as(db, client, user_id)


def _get_tables(client, token) -> dict:
    response = client.get("/api/semantic/tables", headers=auth(token))
    assert response.status_code == 200, response.text
    return response.json()


def _detail(client, token, table_id) -> dict:
    response = client.get(
        f"/api/semantic/tables/{table_id}", headers=auth(token)
    )
    assert response.status_code == 200, response.text
    return response.json()


def _put(client, token, table_id, *, meaning, grain, columns, joins=None):
    return client.put(
        f"/api/semantic/tables/{table_id}",
        json={
            "meaning": meaning,
            "grain": grain,
            "joins": joins or [],
            "columns": columns,
        },
        headers=auth(token),
    )


def _columns(detail, *, blank=None):
    return [
        {
            "column_id": column["id"],
            "meaning": "" if column["id"] == blank else f"What {column['name']} means",
        }
        for column in detail["columns"]
    ]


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
    assert body["tabs"] == {"tables": 3, "kpis": 0}
    assert {table["name"]: table["column_count"] for table in body["tables"]} == {
        name: len(columns) for name, columns in _FIXTURE.items()
    }
    assert all(table["status"] == "needs_work" for table in body["tables"])
    assert all(table["meaning"] == "" for table in body["tables"])
    assert all(table["grain"] == "" for table in body["tables"])

    rows = db.execute(
        text(
            "select column_name, meaning from sl_columns "
            "where tenant_id = :tenant_id"
        ),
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
    assert "fact_monthly_po" in by_name
    assert by_name["fact_monthly_po"]["meaning"] == ""
    assert body["progress"] == {"described": 1, "total": 4}


def test_fully_described_table_becomes_described(client, db):
    tenant = seed_connected_source(db)
    token = _admin_token(client, db, tenant)
    table = next(
        table for table in _get_tables(client, token)["tables"]
        if table["name"] == "dim_vendor"
    )
    detail = _detail(client, token, table["id"])

    response = _put(
        client,
        token,
        table["id"],
        meaning="Vendors we buy from",
        grain="One row per vendor",
        columns=_columns(detail),
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "described"
    assert _get_tables(client, token)["progress"] == {"described": 1, "total": 3}
    assert _detail(client, token, table["id"])["status"] == "described"


def test_partial_description_stays_needs_work(client, db):
    tenant = seed_connected_source(db)
    token = _admin_token(client, db, tenant)
    table = next(
        table for table in _get_tables(client, token)["tables"]
        if table["name"] == "dim_vendor"
    )
    detail = _detail(client, token, table["id"])
    blank_column = detail["columns"][0]["id"]

    partial = _put(
        client,
        token,
        table["id"],
        meaning="Vendors",
        grain="One row per vendor",
        columns=_columns(detail, blank=blank_column),
    )
    assert partial.status_code == 200, partial.text
    assert partial.json()["status"] == "needs_work"

    complete = _put(
        client,
        token,
        table["id"],
        meaning="Vendors",
        grain="One row per vendor",
        columns=_columns(detail),
    )
    assert complete.status_code == 200, complete.text
    assert complete.json()["status"] == "described"


def test_blank_meaning_or_grain_is_rejected(client, db):
    tenant = seed_connected_source(db)
    token = _admin_token(client, db, tenant)
    table = next(
        table for table in _get_tables(client, token)["tables"]
        if table["name"] == "dim_vendor"
    )
    detail = _detail(client, token, table["id"])

    missing_meaning = _put(
        client,
        token,
        table["id"],
        meaning="   ",
        grain="One row per vendor",
        columns=_columns(detail),
    )
    missing_grain = _put(
        client,
        token,
        table["id"],
        meaning="Vendors",
        grain="",
        columns=_columns(detail),
    )

    assert missing_meaning.status_code == 422
    assert "meaning" in missing_meaning.json()["error"]["fields"]
    assert missing_grain.status_code == 422
    assert "grain" in missing_grain.json()["error"]["fields"]

    row = db.execute(
        text(
            "select meaning, grain from sl_tables "
            "where tenant_id = :tenant_id and id = :table_id"
        ),
        {"tenant_id": tenant, "table_id": uuid.UUID(table["id"])},
    ).mappings().one()
    assert row["meaning"] is None
    assert row["grain"] is None


def test_columns_from_another_table_are_rejected(client, db):
    tenant = seed_connected_source(db)
    token = _admin_token(client, db, tenant)
    tables = {
        table["name"]: table for table in _get_tables(client, token)["tables"]
    }
    detail = _detail(client, token, tables["dim_vendor"]["id"])
    other_detail = _detail(client, token, tables["fact_monthly_po"]["id"])

    columns = _columns(detail)
    columns[0]["column_id"] = other_detail["columns"][0]["id"]

    response = _put(
        client,
        token,
        tables["dim_vendor"]["id"],
        meaning="Vendors",
        grain="One row per vendor",
        columns=columns,
    )

    assert response.status_code == 422
    assert "columns" in response.json()["error"]["fields"]

    row = db.execute(
        text(
            "select meaning from sl_tables "
            "where tenant_id = :tenant_id and table_name = 'dim_vendor'"
        ),
        {"tenant_id": tenant},
    ).scalar_one()
    assert row is None


def test_join_is_saved_and_returned(client, db):
    tenant = seed_connected_source(db)
    token = _admin_token(client, db, tenant)
    tables = {
        table["name"]: table for table in _get_tables(client, token)["tables"]
    }
    po = tables["fact_monthly_po"]
    vendor = tables["dim_vendor"]
    detail = _detail(client, token, po["id"])

    response = _put(
        client,
        token,
        po["id"],
        meaning="Purchase orders",
        grain="One row per vendor per month",
        columns=_columns(detail),
        joins=[
            {
                "to_table_id": vendor["id"],
                "from_columns": ["vendor_id"],
                "to_columns": ["vendor_id"],
            }
        ],
    )

    assert response.status_code == 200, response.text
    assert _detail(client, token, po["id"])["joins"] == [
        {
            "to_table_id": vendor["id"],
            "to_table": "dim_vendor",
            "from_columns": ["vendor_id"],
            "to_columns": ["vendor_id"],
        }
    ]


def test_join_without_columns_is_rejected(client, db):
    tenant = seed_connected_source(db)
    token = _admin_token(client, db, tenant)
    tables = {
        table["name"]: table for table in _get_tables(client, token)["tables"]
    }
    po = tables["fact_monthly_po"]
    vendor = tables["dim_vendor"]
    detail = _detail(client, token, po["id"])

    response = _put(
        client,
        token,
        po["id"],
        meaning="Purchase orders",
        grain="One row per vendor per month",
        columns=_columns(detail),
        joins=[
            {
                "to_table_id": vendor["id"],
                "from_columns": [],
                "to_columns": [],
            }
        ],
    )

    assert response.status_code == 422
    assert "joins" in response.json()["error"]["fields"]
    assert db.execute(
        text("select count(*) from sl_relationships where tenant_id = :tenant_id"),
        {"tenant_id": tenant},
    ).scalar_one() == 0


def test_join_to_unknown_table_is_rejected(client, db):
    tenant = seed_connected_source(db)
    token = _admin_token(client, db, tenant)
    tables = {
        table["name"]: table for table in _get_tables(client, token)["tables"]
    }
    po = tables["fact_monthly_po"]
    detail = _detail(client, token, po["id"])

    response = _put(
        client,
        token,
        po["id"],
        meaning="Purchase orders",
        grain="One row per vendor per month",
        columns=_columns(detail),
        joins=[
            {
                "to_table_id": str(uuid.uuid4()),
                "from_columns": ["vendor_id"],
                "to_columns": ["vendor_id"],
            }
        ],
    )

    assert response.status_code == 422
    assert "joins" in response.json()["error"]["fields"]
    assert db.execute(
        text("select count(*) from sl_relationships where tenant_id = :tenant_id"),
        {"tenant_id": tenant},
    ).scalar_one() == 0


def test_joining_a_table_to_itself_is_allowed(client, db):
    tenant = seed_connected_source(db)
    token = _admin_token(client, db, tenant)
    table = next(
        table for table in _get_tables(client, token)["tables"]
        if table["name"] == "fact_monthly_po"
    )
    detail = _detail(client, token, table["id"])

    response = _put(
        client,
        token,
        table["id"],
        meaning="Purchase orders",
        grain="One row per vendor per month",
        columns=_columns(detail),
        joins=[
            {
                "to_table_id": table["id"],
                "from_columns": ["month"],
                "to_columns": ["promised_date"],
            }
        ],
    )

    assert response.status_code == 200, response.text
    assert response.json()["joins"][0]["to_table_id"] == table["id"]


def test_removing_a_join_removes_the_relationship(client, db):
    tenant = seed_connected_source(db)
    token = _admin_token(client, db, tenant)
    tables = {
        table["name"]: table for table in _get_tables(client, token)["tables"]
    }
    po = tables["fact_monthly_po"]
    vendor = tables["dim_vendor"]
    detail = _detail(client, token, po["id"])

    saved = _put(
        client,
        token,
        po["id"],
        meaning="Purchase orders",
        grain="One row per vendor per month",
        columns=_columns(detail),
        joins=[
            {
                "to_table_id": vendor["id"],
                "from_columns": ["vendor_id"],
                "to_columns": ["vendor_id"],
            }
        ],
    )
    assert saved.status_code == 200, saved.text

    db.execute(
        text(
            """
            insert into sl_relationships
                (tenant_id, from_table, from_columns, to_table, to_columns)
            values
                (:tenant_id, 'dim_vendor', array['vendor_id'],
                 'fact_monthly_po', array['vendor_id'])
            """
        ),
        {"tenant_id": tenant},
    )
    db.commit()

    cleared = _put(
        client,
        token,
        po["id"],
        meaning="Purchase orders",
        grain="One row per vendor per month",
        columns=_columns(detail),
        joins=[],
    )
    assert cleared.status_code == 200, cleared.text

    remaining = db.execute(
        text(
            "select from_table from sl_relationships "
            "where tenant_id = :tenant_id order by from_table"
        ),
        {"tenant_id": tenant},
    ).scalars().all()
    assert remaining == ["dim_vendor"]


def test_another_tenants_table_is_invisible(client, db):
    tenant_a = seed_connected_source(db, "Northwind Foods")
    tenant_b = seed_connected_source(db, "Contoso")
    token_a = _admin_token(client, db, tenant_a, "maria@northwind.test")
    token_b = _admin_token(client, db, tenant_b, "alex@contoso.test")

    a_tables = _get_tables(client, token_a)["tables"]
    b_tables = _get_tables(client, token_b)["tables"]
    a_ids = {table["id"] for table in a_tables}
    b_ids = {table["id"] for table in b_tables}
    assert a_ids.isdisjoint(b_ids)

    b_table_id = b_tables[0]["id"]
    read = client.get(
        f"/api/semantic/tables/{b_table_id}", headers=auth(token_a)
    )
    write = client.put(
        f"/api/semantic/tables/{b_table_id}",
        json={"meaning": "x", "grain": "y", "joins": [], "columns": []},
        headers=auth(token_a),
    )

    assert read.status_code == 404
    assert write.status_code == 404


def test_only_tenant_admin_can_edit(client, db):
    tenant = seed_connected_source(db)
    admin_token = _admin_token(client, db, tenant)
    table = _get_tables(client, admin_token)["tables"][0]
    detail = _detail(client, admin_token, table["id"])

    user_id = make_user(db, tenant, "user", "omar@northwind.test")
    user_token = signin_as(db, client, user_id)
    assert client.get(
        "/api/semantic/tables", headers=auth(user_token)
    ).status_code == 403
    assert client.get(
        f"/api/semantic/tables/{table['id']}", headers=auth(user_token)
    ).status_code == 403
    assert _put(
        client,
        user_token,
        table["id"],
        meaning="Vendors",
        grain="One row per vendor",
        columns=_columns(detail),
    ).status_code == 403

    platform_id = make_platform_admin(db)
    platform_token = signin_as(db, client, platform_id)
    assert client.get(
        "/api/semantic/tables", headers=auth(platform_token)
    ).status_code == 409
    assert _put(
        client,
        platform_token,
        table["id"],
        meaning="Vendors",
        grain="One row per vendor",
        columns=_columns(detail),
    ).status_code == 409