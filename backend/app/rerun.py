"""Re-run a saved Query template against the Tenant's Data Source.

A Dataset stores a template with two period placeholders and the number of
days that were used. Opening it resolves those placeholders against today,
validates the Query again and runs it with the row cap. No AI, no Query Log.
"""

from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from app.connectors import ConnectorFactory
from app.errors import AppError
from app.periods import resolve_period, substitute_period
from app.pipeline import connection_fields
from app.query_guard import ROW_CAP, guard_query
from app.repo import (
    DataSourceRecord,
    TenantRecord,
    get_data_source,
    get_tenant_settings,
)

_SOURCE_MESSAGE = (
    "This Dataset cannot run because its Data Source is not connected."
)
_RUN_MESSAGE = "This Dataset could not run. Please try again in a moment."


@dataclass(frozen=True, slots=True)
class LiveResult:
    columns: list[str]
    rows: list[list[Any]]


def _table_names(data_source: DataSourceRecord) -> set[str]:
    """The tables cached by the last passing connection test."""
    tables = data_source.last_structure.get("tables", [])
    return {table["name"] for table in tables if table.get("name")}


def rerun_template(
    session: Session,
    tenant: TenantRecord,
    template: str,
    period_days: int,
    *,
    connector_factory: ConnectorFactory,
    today: date,
) -> LiveResult:
    """Run a stored template live, or raise ``dataset_unavailable`` plainly."""
    data_source = get_data_source(session, tenant.id)
    if data_source is None or data_source.status != "connected":
        raise AppError("dataset_unavailable", _SOURCE_MESSAGE, 409)

    maximum = get_tenant_settings(session, tenant.id).maximum_period_days
    start, end, _ = resolve_period(
        period_days, maximum, today, default_days=period_days
    )
    days = (end - start).days
    connector = connector_factory(connection_fields(data_source))

    try:
        safe_sql, _checks = guard_query(
            substitute_period(template, start, end),
            dialect=connector.dialect(),
            allowed_tables=_table_names(data_source),
            period_days=days,
            project=data_source.fields.get("project_id", ""),
            dataset=data_source.fields.get("dataset", ""),
        )
    except AppError as exc:
        raise AppError("dataset_unavailable", exc.message, 409) from None

    try:
        connector.dry_run(safe_sql)
        result = connector.run(safe_sql, ROW_CAP)
    except AppError:
        raise AppError("dataset_unavailable", _RUN_MESSAGE, 409) from None

    return LiveResult(columns=result.columns, rows=result.rows)
