"""Workbook download and upload through the HTTP seam (ticket 11)."""

import json
from io import BytesIO

from openpyxl import load_workbook
from sqlalchemy import text

from tests.conftest import (
    auth,
    make_platform_admin,
    make_user,
    seed_connected_source,
    signin_as,
)

_WORKBOOK = "/api/semantic/workbook"
_TABLES = "/api/semantic/tables"
_KPIS = "/api/semantic/kpis"
_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_SHEETS = (
    "Tables",
    "Relationships",
    "Columns",
    "KPIs",
    "KPI inputs",
    "KPI rules",
)
_SEMANTIC_TABLES = (
    "sl_tables",
    "sl_columns",
    "sl_relationships",
    "kpis",
    "kpi_inputs",
    "kpi_rules",
)


def _admin_token(client, db, tenant, email="maria@northwind.test") -> str:
    return signin_as(db, client, make_user(db, tenant, "tenant_admin", email))


def _get_tables(client, token) -> list[dict]:
    response = client.get(_TABLES, headers=auth(token))
    assert response.status_code == 200, response.text
    return response.json()["tables"]


def _table_detail(client, token, table_id) -> dict:
    response = client.get(f"{_TABLES}/{table_id}", headers=auth(token))
    assert response.status_code == 200, response.text
    return response.json()


def _save_table(client, token, table, *, joins=None) -> dict:
    detail = _table_detail(client, token, table["id"])
    response = client.put(
        f"{_TABLES}/{table['id']}",
        json={
            "meaning": f"What {table['name']} is about",
            "grain": f"One row per {table['name']}",
            "joins": joins or [],
            "columns": [
                {
                    "column_id": column["id"],
                    "meaning": f"What {column['name']} means",
                }
                for column in detail["columns"]
            ],
        },
        headers=auth(token),
    )
    assert response.status_code == 200, response.text
    return response.json()


def _column_ids(client, token, tables) -> dict[str, str]:
    ids: dict[str, str] = {}
    for table in tables.values():
        detail = _table_detail(client, token, table["id"])
        for column in detail["columns"]:
            ids[f"{table['name']}.{column['name']}"] = column["id"]
    return ids


def seed_full_semantic_layer(
    client, db, *, name: str = "Northwind Foods"
):
    """One tenant with three described tables, one join and one KPI."""
    tenant = seed_connected_source(db, name)
    token = _admin_token(client, db, tenant)
    tables = {table["name"]: table for table in _get_tables(client, token)}

    _save_table(
        client,
        token,
        tables["dim_vendor"],
        joins=[
            {
                "to_table_id": tables["fact_monthly_po"]["id"],
                "from_columns": ["vendor_id"],
                "to_columns": ["vendor_id"],
            }
        ],
    )
    _save_table(client, token, tables["fact_monthly_po"])
    _save_table(client, token, tables["fact_monthly_forecast"])

    sources = _column_ids(client, token, tables)
    response = client.post(
        _KPIS,
        json={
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
                    "source_ref": sources[
                        "fact_monthly_forecast.forecast_units"
                    ],
                    "label": "Forecast units",
                },
                {
                    "source_type": "column",
                    "source_ref": sources["fact_monthly_po.po_units"],
                    "label": "Actual units",
                },
            ],
            "rules": ["A missing forecast counts as 0."],
        },
        headers=auth(token),
    )
    assert response.status_code == 201, response.text
    return tenant, token


def download_workbook(client, token) -> bytes:
    response = client.get(_WORKBOOK, headers=auth(token))
    assert response.status_code == 200, response.text
    return response.content


def open_workbook(data: bytes):
    return load_workbook(BytesIO(data))


def workbook_bytes(workbook) -> bytes:
    stream = BytesIO()
    workbook.save(stream)
    return stream.getvalue()


def upload(
    client,
    token,
    data: bytes,
    *,
    filename: str = "chattics-semantic-layer.xlsx",
):
    return client.post(
        _WORKBOOK,
        files={"file": (filename, data, _XLSX)},
        headers=auth(token),
    )


def sheet_rows(workbook, name: str) -> list[dict]:
    worksheet = workbook[name]
    headers = [cell.value for cell in worksheet[1]]
    return [
        dict(zip(headers, [cell.value for cell in row]))
        for row in worksheet.iter_rows(min_row=2)
    ]


def find_row(workbook, sheet: str, header: str, value: str) -> int:
    worksheet = workbook[sheet]
    headers = [cell.value for cell in worksheet[1]]
    column = headers.index(header) + 1
    for row in range(2, worksheet.max_row + 1):
        if worksheet.cell(row=row, column=column).value == value:
            return row
    raise AssertionError(f"{value!r} not found in {sheet}.{header}")


def cell(workbook, sheet: str, row: int, header: str):
    worksheet = workbook[sheet]
    headers = [cell.value for cell in worksheet[1]]
    return worksheet.cell(row=row, column=headers.index(header) + 1)


def add_structure_table(db, tenant, name: str, columns: list[str]) -> None:
    structure = db.execute(
        text(
            "select last_structure from data_sources "
            "where tenant_id = :tenant_id"
        ),
        {"tenant_id": tenant},
    ).scalar_one()
    structure["tables"].append({"name": name, "columns": columns})
    db.execute(
        text(
            "update data_sources set last_structure = cast(:structure as jsonb) "
            "where tenant_id = :tenant_id"
        ),
        {"tenant_id": tenant, "structure": json.dumps(structure)},
    )
    db.commit()


def raw_snapshot(db, tenant) -> dict:
    """Full rows, including ids and timestamps. Used to prove no write happened."""
    snapshot: dict[str, list[dict]] = {}
    for table in _SEMANTIC_TABLES:
        rows = db.execute(
            text(
                f"select * from {table} "
                "where tenant_id = :tenant_id order by id"
            ),
            {"tenant_id": tenant},
        ).mappings()
        snapshot[table] = [dict(row) for row in rows]
    return snapshot


def content_snapshot(db, tenant) -> dict:
    """Semantic content without ids/timestamps. Used for the no-op roundtrip."""
    queries = {
        "tables": """
            select table_name, coalesce(meaning, ''), coalesce(grain, ''),
                   status
            from sl_tables where tenant_id = :tenant_id
            order by table_name
        """,
        "columns": """
            select t.table_name, c.column_name, coalesce(c.meaning, '')
            from sl_columns c
            join sl_tables t
              on t.tenant_id = c.tenant_id and t.id = c.sl_table_id
            where c.tenant_id = :tenant_id
            order by t.table_name, c.column_name
        """,
        "relationships": """
            select from_table, from_columns, to_table, to_columns
            from sl_relationships where tenant_id = :tenant_id
            order by from_table, to_table, from_columns, to_columns
        """,
        "kpis": """
            select name, coalesce(also_called, ''), coalesce(description, ''),
                   grain, time_column, formula, default_period_days,
                   coalesce(unit, '')
            from kpis where tenant_id = :tenant_id
            order by lower(name)
        """,
        "kpi_inputs": """
            select k.name, i.label, i.source_type,
                   coalesce(t.table_name || '.' || c.column_name, k2.name, '')
            from kpi_inputs i
            join kpis k
              on k.tenant_id = i.tenant_id and k.id = i.kpi_id
            left join sl_columns c
              on i.source_type = 'column'
             and c.tenant_id = i.tenant_id
             and c.id = i.source_ref
            left join sl_tables t
              on t.tenant_id = c.tenant_id and t.id = c.sl_table_id
            left join kpis k2
              on i.source_type = 'kpi'
             and k2.tenant_id = i.tenant_id
             and k2.id = i.source_ref
            where i.tenant_id = :tenant_id
            order by k.name, i.created_at, i.id
        """,
        "kpi_rules": """
            select k.name, r.rule
            from kpi_rules r
            join kpis k
              on k.tenant_id = r.tenant_id and k.id = r.kpi_id
            where r.tenant_id = :tenant_id
            order by k.name, r.created_at, r.id
        """,
    }
    return {
        name: [
            tuple(row)
            for row in db.execute(
                text(sql), {"tenant_id": tenant}
            ).mappings()
        ]
        for name, sql in queries.items()
    }


def assert_invalid(
    client,
    db,
    tenant,
    token,
    data: bytes,
    *,
    sheet: str,
    row: int,
    message_part: str,
) -> list[dict]:
    before = raw_snapshot(db, tenant)
    response = upload(client, token, data)
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "workbook_invalid"
    issues = error["issues"]
    assert any(
        issue["sheet"] == sheet
        and issue["row"] == row
        and message_part in issue["message"]
        for issue in issues
    ), issues
    assert raw_snapshot(db, tenant) == before
    return issues


# ---------------------------------------------------------------------------
# 1. Export
# ---------------------------------------------------------------------------


def test_export_has_six_sheets_with_expected_headers(client, db):
    tenant, token = seed_full_semantic_layer(client, db)

    workbook = open_workbook(download_workbook(client, token))

    assert tuple(workbook.sheetnames) == _SHEETS
    expected = {
        "Tables": ("Table", "Meaning", "Grain"),
        "Relationships": (
            "From Table",
            "From Columns",
            "To Table",
            "To Columns",
        ),
        "Columns": ("Table", "Column", "Meaning"),
        "KPIs": (
            "Name",
            "Also called",
            "Description",
            "Compare at",
            "Time column",
            "Formula",
            "Default period (days)",
            "Unit",
        ),
        "KPI inputs": ("KPI", "Input label", "Source type", "Source"),
        "KPI rules": ("KPI", "Rule"),
    }
    for name, headers in expected.items():
        assert tuple(cell.value for cell in workbook[name][1]) == headers


def test_export_contains_current_definitions(client, db):
    tenant, token = seed_full_semantic_layer(client, db)

    workbook = open_workbook(download_workbook(client, token))

    assert {
        "Table": "dim_vendor",
        "Meaning": "What dim_vendor is about",
        "Grain": "One row per dim_vendor",
    } in sheet_rows(workbook, "Tables")
    relationship = sheet_rows(workbook, "Relationships")[0]
    assert relationship["From Table"] == "dim_vendor"
    assert relationship["From Columns"] == "vendor_id"
    assert relationship["To Table"] == "fact_monthly_po"
    assert relationship["To Columns"] == "vendor_id"
    assert {
        "Table": "dim_vendor",
        "Column": "country",
        "Meaning": "What country means",
    } in sheet_rows(workbook, "Columns")
    kpi = next(
        row
        for row in sheet_rows(workbook, "KPIs")
        if row["Name"] == "Forecast accuracy"
    )
    assert kpi["Formula"] == "100 minus the forecast error"
    assert kpi["Compare at"] == "month"
    assert kpi["Time column"] == "month"
    assert kpi["Default period (days)"] == 30
    assert kpi["Unit"] == "%"
    assert {
        row["Source"] for row in sheet_rows(workbook, "KPI inputs")
    } == {
        "fact_monthly_forecast.forecast_units",
        "fact_monthly_po.po_units",
    }
    assert sheet_rows(workbook, "KPI rules") == [
        {"KPI": "Forecast accuracy", "Rule": "A missing forecast counts as 0."}
    ]


def test_export_has_no_secrets(client, db):
    tenant, token = seed_full_semantic_layer(client, db)

    workbook = open_workbook(download_workbook(client, token))
    values = [
        str(cell.value)
        for worksheet in workbook.worksheets
        for row in worksheet.iter_rows()
        for cell in row
        if cell.value is not None
    ]
    rendered = "\n".join(values)
    assert token not in rendered
    assert "api_key" not in rendered.lower()
    assert "bearer" not in rendered.lower()
    assert "select " not in rendered.lower()


def test_export_content_type_and_filename(client, db):
    tenant, token = seed_full_semantic_layer(client, db)

    response = client.get(_WORKBOOK, headers=auth(token))

    assert response.status_code == 200
    assert response.headers["content-type"] == _XLSX
    assert response.headers["content-disposition"] == (
        'attachment; filename="chattics-semantic-layer.xlsx"'
    )


# ---------------------------------------------------------------------------
# 2. Round-trip
# ---------------------------------------------------------------------------


def test_roundtrip_is_a_no_op(client, db):
    tenant, token = seed_full_semantic_layer(client, db)
    data = download_workbook(client, token)
    before = content_snapshot(db, tenant)

    response = upload(client, token, data)

    assert response.status_code == 200, response.text
    assert response.json() == {"tables": 3, "kpis": 1}
    assert content_snapshot(db, tenant) == before


def test_roundtrip_applies_edits(client, db):
    tenant, token = seed_full_semantic_layer(client, db)
    workbook = open_workbook(download_workbook(client, token))

    table_row = find_row(workbook, "Tables", "Table", "dim_vendor")
    cell(workbook, "Tables", table_row, "Meaning").value = "Vendors we buy from"
    kpi_row = find_row(workbook, "KPIs", "Name", "Forecast accuracy")
    cell(workbook, "KPIs", kpi_row, "Formula").value = "100 minus the error"

    response = upload(client, token, workbook_bytes(workbook))

    assert response.status_code == 200, response.text
    tables = {table["name"]: table for table in _get_tables(client, token)}
    detail = _table_detail(client, token, tables["dim_vendor"]["id"])
    assert detail["meaning"] == "Vendors we buy from"
    kpis = client.get(_KPIS, headers=auth(token)).json()
    assert next(kpi for kpi in kpis if kpi["name"] == "Forecast accuracy")[
        "ai_reading"
    ].find("100 minus the error") >= 0


# ---------------------------------------------------------------------------
# 3. Validation and atomicity
# ---------------------------------------------------------------------------


def test_missing_required_cell(client, db):
    tenant, token = seed_full_semantic_layer(client, db)
    workbook = open_workbook(download_workbook(client, token))
    row = find_row(workbook, "KPIs", "Name", "Forecast accuracy")
    cell(workbook, "KPIs", row, "Formula").value = None

    assert_invalid(
        client,
        db,
        tenant,
        token,
        workbook_bytes(workbook),
        sheet="KPIs",
        row=row,
        message_part="Missing Formula",
    )


def test_unknown_table_with_suggestion(client, db):
    tenant, token = seed_full_semantic_layer(client, db)
    add_structure_table(db, tenant, "fact_delivery", ["vendor_id", "delivery_date"])
    _get_tables(client, token)

    workbook = open_workbook(download_workbook(client, token))
    row = find_row(workbook, "Tables", "Table", "fact_delivery")
    cell(workbook, "Tables", row, "Table").value = "fact_deliveryy"

    issues = assert_invalid(
        client,
        db,
        tenant,
        token,
        workbook_bytes(workbook),
        sheet="Tables",
        row=row,
        message_part="fact_deliveryy",
    )
    assert any(
        "fact_delivery" in (issue["suggestion"] or "") for issue in issues
    )


def test_unknown_column(client, db):
    tenant, token = seed_full_semantic_layer(client, db)
    workbook = open_workbook(download_workbook(client, token))
    row = find_row(workbook, "Columns", "Column", "country")
    cell(workbook, "Columns", row, "Table").value = "fact_monthly_po"

    assert_invalid(
        client,
        db,
        tenant,
        token,
        workbook_bytes(workbook),
        sheet="Columns",
        row=row,
        message_part="Unknown column",
    )


def test_unknown_kpi_in_rule(client, db):
    tenant, token = seed_full_semantic_layer(client, db)
    workbook = open_workbook(download_workbook(client, token))
    row = find_row(workbook, "KPI rules", "KPI", "Forecast accuracy")
    cell(workbook, "KPI rules", row, "KPI").value = "Missing KPI"

    assert_invalid(
        client,
        db,
        tenant,
        token,
        workbook_bytes(workbook),
        sheet="KPI rules",
        row=row,
        message_part="Unknown KPI",
    )


def test_circular_kpis(client, db):
    tenant, token = seed_full_semantic_layer(client, db)
    workbook = open_workbook(download_workbook(client, token))
    first_row = find_row(workbook, "KPIs", "Name", "Forecast accuracy")

    workbook["KPIs"].append(
        [
            "Forest outlook",
            "",
            "",
            "month",
            "month",
            "Forecast next month",
            30,
            "",
        ]
    )
    second_row = workbook["KPIs"].max_row
    workbook["KPI inputs"].append(
        ["Forecast accuracy", "Forest", "kpi", "Forest outlook"]
    )
    workbook["KPI inputs"].append(
        ["Forest outlook", "Accuracy", "kpi", "Forecast accuracy"]
    )

    issues = assert_invalid(
        client,
        db,
        tenant,
        token,
        workbook_bytes(workbook),
        sheet="KPIs",
        row=first_row,
        message_part="Circular",
    )
    assert any(
        issue["sheet"] == "KPIs"
        and issue["row"] == second_row
        and "Circular" in issue["message"]
        for issue in issues
    )


def test_duplicate_kpi_names_in_file(client, db):
    tenant, token = seed_full_semantic_layer(client, db)
    workbook = open_workbook(download_workbook(client, token))

    workbook["KPIs"].append(
        [
            "Forecast Accuracy",
            "",
            "",
            "month",
            "month",
            "Duplicate formula",
            30,
            "",
        ]
    )
    row = workbook["KPIs"].max_row

    assert_invalid(
        client,
        db,
        tenant,
        token,
        workbook_bytes(workbook),
        sheet="KPIs",
        row=row,
        message_part="Duplicate",
    )


def test_join_column_count_mismatch(client, db):
    tenant, token = seed_full_semantic_layer(client, db)
    workbook = open_workbook(download_workbook(client, token))
    row = find_row(workbook, "Relationships", "From Table", "dim_vendor")
    cell(workbook, "Relationships", row, "From Columns").value = (
        "vendor_id, country"
    )

    assert_invalid(
        client,
        db,
        tenant,
        token,
        workbook_bytes(workbook),
        sheet="Relationships",
        row=row,
        message_part="same number",
    )


def test_default_period_above_maximum(client, db):
    tenant, token = seed_full_semantic_layer(client, db)
    workbook = open_workbook(download_workbook(client, token))
    row = find_row(workbook, "KPIs", "Name", "Forecast accuracy")
    cell(workbook, "KPIs", row, "Default period (days)").value = 1825

    assert_invalid(
        client,
        db,
        tenant,
        token,
        workbook_bytes(workbook),
        sheet="KPIs",
        row=row,
        message_part="730",
    )


def test_multiple_issues_are_all_reported(client, db):
    tenant, token = seed_full_semantic_layer(client, db)
    workbook = open_workbook(download_workbook(client, token))

    table_row = find_row(
        workbook, "Tables", "Table", "fact_monthly_forecast"
    )
    cell(workbook, "Tables", table_row, "Table").value = "fact_monthly_forecas"
    kpi_row = find_row(workbook, "KPIs", "Name", "Forecast accuracy")
    cell(workbook, "KPIs", kpi_row, "Formula").value = None
    join_row = find_row(workbook, "Relationships", "From Table", "dim_vendor")
    cell(workbook, "Relationships", join_row, "From Columns").value = (
        "vendor_id, country"
    )

    before = raw_snapshot(db, tenant)
    response = upload(client, token, workbook_bytes(workbook))
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "workbook_invalid"
    seen = {(issue["sheet"], issue["row"]) for issue in error["issues"]}
    assert {
        ("Tables", table_row),
        ("KPIs", kpi_row),
        ("Relationships", join_row),
    } <= seen
    assert raw_snapshot(db, tenant) == before


def test_unreadable_file_is_rejected_plainly(client, db):
    tenant, token = seed_full_semantic_layer(client, db)
    before = raw_snapshot(db, tenant)

    response = upload(
        client,
        token,
        b"not an excel workbook",
        filename="bad.xlsx",
    )

    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "workbook_unreadable"
    assert raw_snapshot(db, tenant) == before


# ---------------------------------------------------------------------------
# 4. Permissions and isolation
# ---------------------------------------------------------------------------


def test_only_tenant_admin_can_use_the_workbook(client, db):
    tenant, admin_token = seed_full_semantic_layer(client, db)
    data = download_workbook(client, admin_token)

    user_token = signin_as(
        db, client, make_user(db, tenant, "user", "user@northwind.test")
    )
    assert upload(client, user_token, data).status_code == 403

    platform_token = signin_as(db, client, make_platform_admin(db))
    response = upload(client, platform_token, data)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "no_selected_tenant"


def test_import_cannot_touch_another_tenant(client, db):
    tenant_a, token_a = seed_full_semantic_layer(client, db, name="Tenant A")
    data = download_workbook(client, token_a)

    tenant_b = seed_connected_source(db, "Tenant B")
    token_b = _admin_token(client, db, tenant_b, "b@northwind.test")
    _get_tables(client, token_b)

    before_a = raw_snapshot(db, tenant_a)
    response = upload(client, token_b, data)

    assert response.status_code == 200, response.text
    assert raw_snapshot(db, tenant_a) == before_a
    meaning = db.execute(
        text(
            "select meaning from sl_tables "
            "where tenant_id = :tenant_id and table_name = 'dim_vendor'"
        ),
        {"tenant_id": tenant_b},
    ).scalar_one()
    assert meaning == "What dim_vendor is about"