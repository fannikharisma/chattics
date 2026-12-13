"""The single data-access module: SQL for app data lives here and nowhere else.

Tenant isolation (conventions §6): every function that touches tenant-owned
data takes ``tenant_id`` as its first argument and filters on it inside the
SQL — including lookups by id and platform-admin paths.
"""

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID
from app.kpis import KpiDefinition, KpiSource, input_text
from app.workbook_import import (
    WorkbookColumn,
    WorkbookImport,
    WorkbookKpi,
    WorkbookRelationship,
    WorkbookTable,
)

from sqlalchemy import text
from sqlalchemy.orm import Session
###############################


def ping(session: Session) -> None:
    """Round-trip to the database. Raises on a broken connection."""
    session.execute(text("select 1"))


def ensure_tenant(session: Session, name: str) -> UUID:
    existing = session.execute(
        text(
            "select id from tenants where name = :name "
            "order by created_at, id limit 1"
        ),
        {"name": name},
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    return session.execute(
        text("insert into tenants (name, status) values (:name, 'active') returning id"),
        {"name": name},
    ).scalar_one()


def ensure_user(
    session: Session,
    tenant_id: UUID,
    full_name: str,
    email: str,
    role: str,
) -> UUID:
    existing = session.execute(
        text(
            "select id from users "
            "where tenant_id = :tenant_id and lower(email) = lower(:email)"
        ),
        {"tenant_id": tenant_id, "email": email},
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    return session.execute(
        text(
            "insert into users (tenant_id, full_name, email, role, status) "
            "values (:tenant_id, :full_name, :email, :role, 'active') returning id"
        ),
        {
            "tenant_id": tenant_id,
            "full_name": full_name,
            "email": email,
            "role": role,
        },
    ).scalar_one()


def ensure_platform_admin(session: Session, full_name: str, email: str) -> UUID:
    existing = session.execute(
        text(
            "select id from users "
            "where tenant_id is null and lower(email) = lower(:email)"
        ),
        {"email": email},
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    return session.execute(
        text(
            "insert into users (tenant_id, full_name, email, role, status) "
            "values (null, :full_name, :email, 'platform_admin', 'active') returning id"
        ),
        {"full_name": full_name, "email": email},
    ).scalar_one()


@dataclass(frozen=True, slots=True)
class UserRecord:
    id: UUID
    tenant_id: UUID | None
    full_name: str
    role: str
    status: str
    selected_tenant_id: UUID | None


def get_user_for_identity(session: Session, user_id: UUID) -> UserRecord | None:
    """Load the users row a token points at.

    Identity resolution happens before any Tenant context exists, so this is a
    deliberately named platform lookup rather than a tenant-scoped query.
    """
    row = session.execute(
        text(
            "select id, tenant_id, full_name, role, status, selected_tenant_id "
            "from users where id = :user_id"
        ),
        {"user_id": user_id},
    ).mappings().one_or_none()
    return UserRecord(**dict(row)) if row is not None else None


@dataclass(frozen=True, slots=True)
class PublicTenant:
    id: UUID
    name: str


def get_tenant_status(session: Session, tenant_id: UUID) -> str | None:
    """Tenant status for sign-in, before any tenant context exists.

    ``tenants`` is the Tenant itself, not tenant-owned data, so this is an
    explicitly named platform lookup rather than a tenant-scoped query.
    """
    return session.execute(
        text("select status from tenants where id = :tenant_id"),
        {"tenant_id": tenant_id},
    ).scalar_one_or_none()


@dataclass(frozen=True, slots=True)
class TenantRecord:
    id: UUID
    name: str
    status: str


def get_tenant(session: Session, tenant_id: UUID) -> TenantRecord | None:
    """Load one Tenant for identity/context resolution.

    ``tenants`` is the Tenant itself, not tenant-owned data, so this is an
    explicitly named platform lookup rather than a tenant-scoped query.
    """
    row = session.execute(
        text("select id, name, status from tenants where id = :tenant_id"),
        {"tenant_id": tenant_id},
    ).mappings().one_or_none()
    return TenantRecord(**dict(row)) if row is not None else None


def set_selected_tenant(
    session: Session, platform_admin_id: UUID, tenant_id: UUID
) -> None:
    """Point a Platform Admin at a Tenant. The caller commits.

    Only a Platform Admin row (no Tenant of its own) may hold a selection, so
    the role check is part of the SQL.
    """
    session.execute(
        text(
            "update users set selected_tenant_id = :tenant_id "
            "where id = :user_id and role = 'platform_admin' and tenant_id is null"
        ),
        {"tenant_id": tenant_id, "user_id": platform_admin_id},
    )


def clear_selected_tenant(session: Session, user_id: UUID) -> None:
    """Forget a Platform Admin's Selected Tenant. The caller commits."""
    session.execute(
        text(
            "update users set selected_tenant_id = null "
            "where id = :user_id and role = 'platform_admin'"
        ),
        {"user_id": user_id},
    )


def find_user_by_email(
    session: Session, tenant_id: UUID, email: str
) -> UserRecord | None:
    """Look a person up inside one Tenant; the Tenant filter is in the SQL."""
    row = session.execute(
        text(
            "select id, tenant_id, full_name, role, status, selected_tenant_id "
            "from users "
            "where tenant_id = :tenant_id and lower(email) = lower(:email)"
        ),
        {"tenant_id": tenant_id, "email": email},
    ).mappings().one_or_none()
    return UserRecord(**dict(row)) if row is not None else None


def find_platform_admin_by_email(session: Session, email: str) -> UserRecord | None:
    """The one deliberately platform-wide lookup: Platform Admins have no Tenant."""
    row = session.execute(
        text(
            "select id, tenant_id, full_name, role, status, selected_tenant_id "
            "from users "
            "where tenant_id is null and role = 'platform_admin' "
            "and lower(email) = lower(:email)"
        ),
        {"email": email},
    ).mappings().one_or_none()
    return UserRecord(**dict(row)) if row is not None else None


def list_active_tenants_public(session: Session) -> list[PublicTenant]:
    """Active Tenants only, id + name only — the sign-in dropdown's public read."""
    rows = session.execute(
        text(
            "select id, name from tenants "
            "where status = 'active' order by lower(name), id"
        )
    ).mappings().all()
    return [PublicTenant(**dict(row)) for row in rows]

@dataclass(frozen=True, slots=True)
class TenantSummary:
    """One row of the Platform Admin's Tenants table."""

    id: UUID
    name: str
    status: str
    data_source_state: str
    user_count: int
    admin_email: str | None
    created_at: datetime


_TENANT_SUMMARY_SELECT = """
select
    t.id,
    t.name,
    t.status,
    coalesce(ds.status, 'not_connected') as data_source_state,
    (select count(*) from users u where u.tenant_id = t.id) as user_count,
    admin.email as admin_email,
    t.created_at
from tenants t
left join data_sources ds on ds.tenant_id = t.id
left join lateral (
    select u.email
    from users u
    where u.tenant_id = t.id and u.role = 'tenant_admin'
    order by u.created_at, u.id
    limit 1
) admin on true
"""


def list_tenants_for_platform_admin(
    session: Session, search: str | None, status: str
) -> list[TenantSummary]:
    """Every Tenant, optionally filtered. ``tenants`` is not tenant-owned data."""
    search = search.strip() if search else None
    conditions = ["(:status = 'all' or t.status = :status)"]
    params: dict[str, object] = {"status": status}
    if search:
        conditions.append("(t.name ilike :pattern or admin.email ilike :pattern)")
        params["pattern"] = f"%{search}%"
    rows = session.execute(
        text(
            _TENANT_SUMMARY_SELECT
            + " where "
            + " and ".join(conditions)
            + " order by lower(t.name), t.id"
        ),
        params,
    ).mappings().all()
    return [TenantSummary(**dict(row)) for row in rows]


def get_tenant_summary(session: Session, tenant_id: UUID) -> TenantSummary | None:
    row = session.execute(
        text(_TENANT_SUMMARY_SELECT + " where t.id = :tenant_id"),
        {"tenant_id": tenant_id},
    ).mappings().one_or_none()
    return TenantSummary(**dict(row)) if row is not None else None


def create_tenant_with_admin(
    session: Session, name: str, admin_full_name: str, admin_email: str
) -> TenantSummary:
    """Insert Tenant + first Tenant Admin + default settings; the caller commits."""
    tenant_id = session.execute(
        text("insert into tenants (name) values (:name) returning id"),
        {"name": name},
    ).scalar_one()
    session.execute(
        text(
            "insert into users (tenant_id, full_name, email, role, status) "
            "values (:tenant_id, :full_name, :email, 'tenant_admin', 'active')"
        ),
        {
            "tenant_id": tenant_id,
            "full_name": admin_full_name,
            "email": admin_email,
        },
    )
    session.execute(
        text(
            "insert into tenant_settings (tenant_id, maximum_period_days) "
            "values (:tenant_id, 730)"
        ),
        {"tenant_id": tenant_id},
    )
    summary = get_tenant_summary(session, tenant_id)
    if summary is None:
        raise RuntimeError("Tenant disappeared inside its creation transaction.")
    return summary


def update_tenant(
    session: Session,
    tenant_id: UUID,
    *,
    name: str | None = None,
    status: str | None = None,
) -> None:
    if name is not None:
        session.execute(
            text("update tenants set name = :name where id = :tenant_id"),
            {"name": name, "tenant_id": tenant_id},
        )
    if status is not None:
        session.execute(
            text("update tenants set status = :status where id = :tenant_id"),
            {"status": status, "tenant_id": tenant_id},
        )
        if status == "disabled":
            session.execute(
                text(
                    "update users set selected_tenant_id = null "
                    "where selected_tenant_id = :tenant_id"
                ),
                {"tenant_id": tenant_id},
            )


def get_first_tenant_admin_id(session: Session, tenant_id: UUID) -> UUID | None:
    return session.execute(
        text(
            "select id from users "
            "where tenant_id = :tenant_id and role = 'tenant_admin' "
            "order by created_at, id limit 1"
        ),
        {"tenant_id": tenant_id},
    ).scalar_one_or_none()


def email_taken_in_tenant(
    session: Session,
    tenant_id: UUID,
    email: str,
    *,
    exclude_user_id: UUID | None = None,
) -> bool:
    sql = (
        "select 1 from users where tenant_id = :tenant_id "
        "and lower(email) = lower(:email)"
    )
    params: dict[str, object] = {"tenant_id": tenant_id, "email": email}
    if exclude_user_id is not None:
        sql += " and id <> :exclude_user_id"
        params["exclude_user_id"] = exclude_user_id
    return (
        session.execute(text(sql + " limit 1"), params).scalar_one_or_none()
        is not None
    )


def set_tenant_admin_email(
    session: Session, tenant_id: UUID, email: str, full_name: str
) -> None:
    admin_id = get_first_tenant_admin_id(session, tenant_id)
    if admin_id is None:
        session.execute(
            text(
                "insert into users (tenant_id, full_name, email, role, status) "
                "values (:tenant_id, :full_name, :email, 'tenant_admin', 'active')"
            ),
            {"tenant_id": tenant_id, "full_name": full_name, "email": email},
        )
        return
    session.execute(
        text(
            "update users set email = :email "
            "where tenant_id = :tenant_id and id = :admin_id"
        ),
        {"email": email, "tenant_id": tenant_id, "admin_id": admin_id},
    )


@dataclass(frozen=True, slots=True)
class UserSummary:
    """One row of the Tenant Admin's Users table."""

    id: UUID
    full_name: str
    email: str
    role: str
    status: str


_USER_SUMMARY_SELECT = """
select id, full_name, email, role, status
from users
where tenant_id = :tenant_id
"""


def list_users_for_tenant(
    session: Session,
    tenant_id: UUID,
    search: str | None,
    role: str,
    status: str,
) -> list[UserSummary]:
    """The Tenant's Users, filtered in SQL. Search matches name or email."""
    search = search.strip() if search else None
    conditions = [
        "(:role = 'all' or role = :role)",
        "(:status = 'all' or status = :status)",
    ]
    params: dict[str, object] = {
        "tenant_id": tenant_id,
        "role": role,
        "status": status,
    }
    if search:
        conditions.append("(full_name ilike :pattern or email ilike :pattern)")
        params["pattern"] = f"%{search}%"

    rows = session.execute(
        text(
            _USER_SUMMARY_SELECT
            + " and "
            + " and ".join(conditions)
            + " order by lower(full_name), id"
        ),
        params,
    ).mappings().all()
    return [UserSummary(**dict(row)) for row in rows]


def get_user_summary(
    session: Session, tenant_id: UUID, user_id: UUID
) -> UserSummary | None:
    row = session.execute(
        text(_USER_SUMMARY_SELECT + " and id = :user_id"),
        {"tenant_id": tenant_id, "user_id": user_id},
    ).mappings().one_or_none()
    return UserSummary(**dict(row)) if row is not None else None


def create_user(
    session: Session, tenant_id: UUID, full_name: str, email: str, role: str
) -> UserSummary:
    """Insert a User in one Tenant with status active; the caller commits."""
    user_id = session.execute(
        text(
            "insert into users (tenant_id, full_name, email, role, status) "
            "values (:tenant_id, :full_name, :email, :role, 'active') returning id"
        ),
        {
            "tenant_id": tenant_id,
            "full_name": full_name,
            "email": email,
            "role": role,
        },
    ).scalar_one()
    user = get_user_summary(session, tenant_id, user_id)
    if user is None:
        raise RuntimeError("User disappeared inside its creation transaction.")
    return user


def update_user(
    session: Session,
    tenant_id: UUID,
    user_id: UUID,
    *,
    full_name: str | None = None,
    role: str | None = None,
    status: str | None = None,
) -> None:
    """Change editable fields on one User in one Tenant; the caller commits."""
    assignments: list[str] = []
    params: dict[str, object] = {"tenant_id": tenant_id, "user_id": user_id}

    if full_name is not None:
        assignments.append("full_name = :full_name")
        params["full_name"] = full_name
    if role is not None:
        assignments.append("role = :role")
        params["role"] = role
    if status is not None:
        assignments.append("status = :status")
        params["status"] = status
    if not assignments:
        return

    session.execute(
        text(
            "update users set "
            + ", ".join(assignments)
            + " where tenant_id = :tenant_id and id = :user_id"
        ),
        params,
    )


def count_active_tenant_admins(session: Session, tenant_id: UUID) -> int:
    return int(
        session.execute(
            text(
                "select count(*) from users "
                "where tenant_id = :tenant_id "
                "and role = 'tenant_admin' and status = 'active'"
            ),
            {"tenant_id": tenant_id},
        ).scalar_one()
    )


@dataclass(frozen=True, slots=True)
class DataSourceRecord:
    engine: str
    method: str
    fields: dict[str, str]
    status: str
    tested_at: datetime | None
    last_structure: dict[str, Any]


def get_data_source(session: Session, tenant_id: UUID) -> DataSourceRecord | None:
    """The Tenant's one Data Source row. Tenant filter is in the SQL."""
    row = session.execute(
        text(
            "select engine, method, fields, status, tested_at, last_structure "
            "from data_sources where tenant_id = :tenant_id"
        ),
        {"tenant_id": tenant_id},
    ).mappings().one_or_none()
    return DataSourceRecord(**dict(row)) if row is not None else None


def record_data_source_test(
    session: Session,
    tenant_id: UUID,
    *,
    engine: str,
    method: str,
    fields: dict[str, str],
    fingerprint: str,
    structure: dict[str, Any],
) -> None:
    """Store a passing test as pending. The caller commits."""
    session.execute(
        text(
            """
            insert into data_sources
                (tenant_id, engine, method, fields, status,
                 test_fingerprint, tested_at, last_structure)
            values
                (:tenant_id, :engine, :method, cast(:fields as jsonb),
                 'not_connected', :fingerprint, now(), cast(:structure as jsonb))
            on conflict (tenant_id) do update set
                engine = excluded.engine,
                method = excluded.method,
                fields = excluded.fields,
                status = 'not_connected',
                test_fingerprint = excluded.test_fingerprint,
                tested_at = excluded.tested_at,
                last_structure = excluded.last_structure
            """
        ),
        {
            "tenant_id": tenant_id,
            "engine": engine,
            "method": method,
            "fields": json.dumps(fields, sort_keys=True),
            "fingerprint": fingerprint,
            "structure": json.dumps(structure),
        },
    )


def connect_data_source(
    session: Session,
    tenant_id: UUID,
    *,
    fields: dict[str, str],
    fingerprint: str,
) -> bool:
    """Flip a tested row to connected. False means no matching test."""
    result = session.execute(
        text(
            "update data_sources "
            "set fields = cast(:fields as jsonb), status = 'connected', "
            "tested_at = now() "
            "where tenant_id = :tenant_id and test_fingerprint = :fingerprint"
        ),
        {
            "tenant_id": tenant_id,
            "fields": json.dumps(fields, sort_keys=True),
            "fingerprint": fingerprint,
        },
    )
    return result.rowcount == 1


@dataclass(frozen=True, slots=True)
class ModelSettingsRecord:
    provider: str | None
    model_name: str | None
    address: str | None
    api_key_encrypted: str | None
    status: str
    tested_at: datetime | None


def get_model_settings(
    session: Session, tenant_id: UUID
) -> ModelSettingsRecord | None:
    """The Tenant's one model row. Tenant filter is in the SQL."""
    row = session.execute(
        text(
            "select provider, model_name, address, api_key_encrypted, status, "
            "tested_at from model_settings where tenant_id = :tenant_id"
        ),
        {"tenant_id": tenant_id},
    ).mappings().one_or_none()
    return ModelSettingsRecord(**dict(row)) if row is not None else None


def record_model_settings_test(
    session: Session,
    tenant_id: UUID,
    *,
    fingerprint: str,
) -> None:
    """Store a passing test as pending. The caller commits.

    Only the fingerprint and test time change: provider, model, address and the
    key stay whatever was saved before. Nothing becomes the live model yet.
    """
    session.execute(
        text(
            """
            insert into model_settings (tenant_id, test_fingerprint, tested_at)
            values (:tenant_id, :fingerprint, now())
            on conflict (tenant_id) do update set
                test_fingerprint = excluded.test_fingerprint,
                tested_at = excluded.tested_at
            """
        ),
        {"tenant_id": tenant_id, "fingerprint": fingerprint},
    )


def save_model_settings(
    session: Session,
    tenant_id: UUID,
    *,
    provider: str,
    model_name: str,
    address: str,
    api_key_encrypted: str | None,
    fingerprint: str,
) -> bool:
    """Flip a tested row to working. False means no matching test.

    ``api_key_encrypted`` is None when the Admin left the key field empty, so
    the existing ciphertext is kept untouched.
    """
    result = session.execute(
        text(
            """
            update model_settings
            set provider = :provider,
                model_name = :model_name,
                address = :address,
                api_key_encrypted = coalesce(
                    cast(:api_key_encrypted as text), api_key_encrypted
                ),
                status = 'working'
            where tenant_id = :tenant_id and test_fingerprint = :fingerprint
            """
        ),
        {
            "tenant_id": tenant_id,
            "provider": provider,
            "model_name": model_name,
            "address": address,
            "api_key_encrypted": api_key_encrypted,
            "fingerprint": fingerprint,
        },
    )
    return result.rowcount == 1


@dataclass(frozen=True, slots=True)
class TenantSettingsRecord:
    maximum_period_days: int


def get_tenant_settings(
    session: Session, tenant_id: UUID
) -> TenantSettingsRecord:
    """The Tenant's period rule; the schema default when no row exists yet."""
    maximum = session.execute(
        text(
            "select maximum_period_days from tenant_settings "
            "where tenant_id = :tenant_id"
        ),
        {"tenant_id": tenant_id},
    ).scalar_one_or_none()
    return TenantSettingsRecord(maximum_period_days=730 if maximum is None else maximum)


@dataclass(frozen=True, slots=True)
class ConversationRecord:
    id: UUID
    user_id: UUID
    title: str


def get_conversation(
    session: Session,
    tenant_id: UUID,
    conversation_id: UUID,
    user_id: UUID,
) -> ConversationRecord | None:
    """One Conversation the caller owns. Tenant and owner filters are in the SQL."""
    row = session.execute(
        text(
            """
            select id, user_id, title from conversations
            where tenant_id = :tenant_id
              and id = :conversation_id
              and user_id = :user_id
            """
        ),
        {
            "tenant_id": tenant_id,
            "conversation_id": conversation_id,
            "user_id": user_id,
        },
    ).mappings().one_or_none()
    return ConversationRecord(**dict(row)) if row is not None else None


def list_kpis(session: Session, tenant_id: UUID) -> list["KpiBrief"]:
    """Every saved KPI of the Tenant, shaped for the briefing.

    Three queries whatever the KPI count: the KPIs, their input labels and
    their rules.
    """
    from app.briefing import KpiBrief

    rows = session.execute(
        text(
            """
            select id, name, also_called, description, grain, time_column,
                   formula, default_period_days, unit
            from kpis
            where tenant_id = :tenant_id
            order by lower(name)
            """
        ),
        {"tenant_id": tenant_id},
    ).mappings().all()
    inputs: dict[UUID, list[str]] = {}
    for row in session.execute(
        text(
            """
            select i.kpi_id, i.label,
                   coalesce(c.column_name, k.name, '') as source_name
            from kpi_inputs i
            left join sl_columns c
              on i.source_type = 'column'
             and c.tenant_id = i.tenant_id
             and c.id = i.source_ref
            left join kpis k
              on i.source_type = 'kpi'
             and k.tenant_id = i.tenant_id
             and k.id = i.source_ref
            where i.tenant_id = :tenant_id
            order by i.created_at, i.id
            """
        ),
        {"tenant_id": tenant_id},
    ).mappings():
        inputs.setdefault(row["kpi_id"], []).append(
            input_text(row["label"], row["source_name"])
        )
    rules: dict[UUID, list[str]] = {}
    for row in session.execute(
        text(
            "select kpi_id, rule from kpi_rules "
            "where tenant_id = :tenant_id order by created_at, id"
        ),
        {"tenant_id": tenant_id},
    ).mappings():
        rules.setdefault(row["kpi_id"], []).append(row["rule"])
    return [
        KpiBrief(
            name=row["name"],
            grain=row["grain"],
            time_column=row["time_column"],
            formula=row["formula"],
            also_called=row["also_called"],
            description=row["description"],
            unit=row["unit"],
            default_period_days=row["default_period_days"],
            inputs=tuple(inputs.get(row["id"], ())),
            rules=tuple(rules.get(row["id"], ())),
            id=row["id"],
        )
        for row in rows
    ]


def add_message(
    session: Session,
    tenant_id: UUID,
    conversation_id: UUID,
    role: str,
    kind: str,
    content: dict[str, Any],
    query_log_id: UUID | None = None,
) -> UUID:
    """One message row. The caller commits."""
    return session.execute(
        text(
            """
            insert into messages
                (tenant_id, conversation_id, role, kind, content, query_log_id)
            values (:tenant_id, :conversation_id, :role, :kind,
                    cast(:content as jsonb), :query_log_id)
            returning id
            """
        ),
        {
            "tenant_id": tenant_id,
            "conversation_id": conversation_id,
            "role": role,
            "kind": kind,
            "content": json.dumps(content),
            "query_log_id": query_log_id,
        },
    ).scalar_one()


def add_query_log(
    session: Session,
    tenant_id: UUID,
    *,
    user_id: UUID,
    conversation_id: UUID | None,
    question: str,
    query_text: str | None,
    query_template: str | None,
    period_days: int | None,
    kpi_id: UUID | None,
    assumption_text: str | None,
    verdict: str,
    result: str,
    row_count: int | None,
    duration_ms: int | None,
    trimmed: bool,
    retry_note: str | None,
    checks: dict[str, str],
    error_message: str | None = None,
) -> UUID:
    """The permanent record of one ask. The caller commits."""
    return session.execute(
        text(
            """
            insert into query_log
                (tenant_id, user_id, conversation_id, question, query_text,
                 query_template, period_days, kpi_id, assumption_text, verdict,
                 result, row_count, duration_ms, trimmed, retry_note, checks,
                 error_message)
            values
                (:tenant_id, :user_id, :conversation_id, :question, :query_text,
                 :query_template, :period_days, :kpi_id, :assumption_text,
                 :verdict, :result, :row_count, :duration_ms, :trimmed,
                 :retry_note, cast(:checks as jsonb), :error_message)
            returning id
            """
        ),
        {
            "tenant_id": tenant_id,
            "user_id": user_id,
            "conversation_id": conversation_id,
            "question": question,
            "query_text": query_text,
            "query_template": query_template,
            "period_days": period_days,
            "kpi_id": kpi_id,
            "assumption_text": assumption_text,
            "verdict": verdict,
            "result": result,
            "row_count": row_count,
            "duration_ms": duration_ms,
            "trimmed": trimmed,
            "retry_note": retry_note,
            "checks": json.dumps(checks),
            "error_message": error_message,
        },
    ).scalar_one()


@dataclass(frozen=True, slots=True)
class QueryLogAsker:
    """One person who asked at least once in this Tenant."""

    id: UUID
    name: str
    role: str


@dataclass(frozen=True, slots=True)
class QueryLogListItem:
    """One row of the Query Log table. Deliberately has no Query text."""

    id: UUID
    created_at: datetime
    asked_by_id: UUID
    asked_by_name: str
    asked_by_role: str
    question: str
    verdict: str
    result: str


@dataclass(frozen=True, slots=True)
class QueryLogPage:
    items: list[QueryLogListItem]
    total: int
    askers: list[QueryLogAsker]


def _query_log_filters(
    tenant_id: UUID,
    search: str | None,
    user_id: UUID | None,
    verdict: str,
    result: str,
    limit: int,
    offset: int,
) -> tuple[str, dict[str, Any]]:
    """Build the WHERE clause and parameters for one filtered page."""
    conditions = ["q.tenant_id = :tenant_id"]
    params: dict[str, Any] = {
        "tenant_id": tenant_id,
        "limit": limit,
        "offset": offset,
    }
    search = search.strip() if search else None
    if search:
        conditions.append("q.question ilike :pattern")
        params["pattern"] = f"%{search}%"
    if user_id is not None:
        conditions.append("q.user_id = :user_id")
        params["user_id"] = user_id
    if verdict != "all":
        conditions.append("q.verdict = :verdict")
        params["verdict"] = verdict
    if result != "all":
        conditions.append("q.result = :result")
        params["result"] = result
    return " and ".join(conditions), params


def _query_log_askers(session: Session, tenant_id: UUID) -> list[QueryLogAsker]:
    """People who have at least one log entry, for the filter menu."""
    rows = session.execute(
        text(
            """
            select u.id, u.full_name as name, u.role
            from users u
            where u.id in (
                select distinct user_id from query_log
                where tenant_id = :tenant_id
            )
            order by lower(u.full_name), u.id
            """
        ),
        {"tenant_id": tenant_id},
    ).mappings()
    return [QueryLogAsker(**dict(row)) for row in rows]


def list_query_log(
    session: Session,
    tenant_id: UUID,
    *,
    search: str | None,
    user_id: UUID | None,
    verdict: str,
    result: str,
    limit: int,
    offset: int,
) -> QueryLogPage:
    """One page of the Tenant's log, newest first, plus filter options.

    ``count(*) over ()`` returns the filtered total with the page, so the list
    is one query. The askers query is small and uses indexed columns.
    """
    where, params = _query_log_filters(
        tenant_id, search, user_id, verdict, result, limit, offset
    )
    rows = session.execute(
        text(
            """
            select q.id, q.created_at, q.question, q.verdict, q.result,
                   q.user_id as asked_by_id,
                   u.full_name as asked_by_name, u.role as asked_by_role,
                   count(*) over () as total
            from query_log q
            join users u on u.id = q.user_id
            where """
            + where
            + """
            order by q.created_at desc, q.id desc
            limit :limit offset :offset
            """
        ),
        params,
    ).mappings().all()

    return QueryLogPage(
        items=[
            QueryLogListItem(
                id=row["id"],
                created_at=row["created_at"],
                asked_by_id=row["asked_by_id"],
                asked_by_name=row["asked_by_name"],
                asked_by_role=row["asked_by_role"],
                question=row["question"],
                verdict=row["verdict"],
                result=row["result"],
            )
            for row in rows
        ],
        total=int(rows[0]["total"]) if rows else 0,
        askers=_query_log_askers(session, tenant_id),
    )


@dataclass(frozen=True, slots=True)
class QueryLogDetail:
    """One permanent entry with everything the audit panel needs."""

    id: UUID
    created_at: datetime
    question: str
    verdict: str
    result: str
    row_count: int | None
    duration_ms: int | None
    error_message: str | None
    assumption_text: str | None
    trimmed: bool
    period_days: int | None
    retry_note: str | None
    query_text: str | None
    checks: dict[str, str]
    asker_id: UUID
    asker_name: str
    asker_email: str
    asker_role: str
    kpi_name: str | None


def get_query_log_entry(
    session: Session, tenant_id: UUID, entry_id: UUID
) -> QueryLogDetail | None:
    """One entry, or None when it is not in this Tenant."""
    row = session.execute(
        text(
            """
            select q.id, q.created_at, q.question, q.verdict, q.result,
                   q.row_count, q.duration_ms, q.error_message,
                   q.assumption_text, q.trimmed, q.period_days, q.retry_note,
                   q.query_text, q.checks,
                   u.id as asker_id, u.full_name as asker_name,
                   u.email as asker_email, u.role as asker_role,
                   k.name as kpi_name
            from query_log q
            join users u on u.id = q.user_id
            left join kpis k
              on k.tenant_id = q.tenant_id and k.id = q.kpi_id
            where q.tenant_id = :tenant_id and q.id = :entry_id
            """
        ),
        {"tenant_id": tenant_id, "entry_id": entry_id},
    ).mappings().one_or_none()
    return QueryLogDetail(**dict(row)) if row is not None else None


CONVERSATION_PLACEHOLDER_TITLE = "New conversation"

_TITLE_LENGTH = 60


@dataclass(frozen=True, slots=True)
class ConversationSummary:
    id: UUID
    title: str
    updated_at: datetime


def list_conversations(
    session: Session, tenant_id: UUID, user_id: UUID
) -> list[ConversationSummary]:
    """The caller's own Conversations, newest first."""
    rows = session.execute(
        text(
            """
            select id, title, updated_at from conversations
            where tenant_id = :tenant_id and user_id = :user_id
            order by updated_at desc, id desc
            """
        ),
        {"tenant_id": tenant_id, "user_id": user_id},
    ).mappings().all()
    return [ConversationSummary(**dict(row)) for row in rows]


def create_conversation(
    session: Session, tenant_id: UUID, user_id: UUID
) -> UUID:
    """An empty Conversation with a placeholder title. The caller commits."""
    return session.execute(
        text(
            """
            insert into conversations (tenant_id, user_id, title)
            values (:tenant_id, :user_id, :title)
            returning id
            """
        ),
        {
            "tenant_id": tenant_id,
            "user_id": user_id,
            "title": CONVERSATION_PLACEHOLDER_TITLE,
        },
    ).scalar_one()


def record_conversation_activity(
    session: Session, tenant_id: UUID, conversation_id: UUID, question: str
) -> None:
    """Move the Conversation to the top and title it from its first Question."""
    session.execute(
        text(
            """
            update conversations
            set updated_at = now(),
                title = case
                    when title = :placeholder then :title
                    else title
                end
            where tenant_id = :tenant_id and id = :conversation_id
            """
        ),
        {
            "tenant_id": tenant_id,
            "conversation_id": conversation_id,
            "placeholder": CONVERSATION_PLACEHOLDER_TITLE,
            "title": question[:_TITLE_LENGTH],
        },
    )


@dataclass(frozen=True, slots=True)
class MessageRecord:
    id: UUID
    role: str
    kind: str
    content: dict[str, Any]
    verdict: str | None
    created_at: datetime
    query_text: str | None = None
    result: str | None = None


def list_messages(
    session: Session, tenant_id: UUID, conversation_id: UUID, user_id: UUID
) -> list[MessageRecord]:
    """One Conversation's messages, oldest first, with each verdict."""
    rows = session.execute(
        text(
            """
            select m.id, m.role, m.kind, m.content, q.verdict, m.created_at
            from messages m
            join conversations c
              on c.id = m.conversation_id and c.tenant_id = m.tenant_id
            left join query_log q
              on q.id = m.query_log_id and q.tenant_id = m.tenant_id
            where m.tenant_id = :tenant_id
              and m.conversation_id = :conversation_id
              and c.user_id = :user_id
            order by m.created_at, m.id
            """
        ),
        {
            "tenant_id": tenant_id,
            "conversation_id": conversation_id,
            "user_id": user_id,
        },
    ).mappings().all()
    return [MessageRecord(**dict(row)) for row in rows]

@dataclass(frozen=True, slots=True)
class LastAssistantRecord:
    kind: str
    content: dict[str, Any]
    question: str | None


def get_last_assistant_message(
    session: Session, tenant_id: UUID, conversation_id: UUID
) -> LastAssistantRecord | None:
    """The newest assistant message and the Question that led to it.

    One row, indexed lookup, no rows of data and no Query text.
    """
    row = session.execute(
        text(
            """
            select a.kind, a.content, p.content->>'text' as question
            from messages a
            left join lateral (
                select u.content
                from messages u
                where u.tenant_id = a.tenant_id
                  and u.conversation_id = a.conversation_id
                  and u.role = 'user'
                  and (u.created_at, u.id) < (a.created_at, a.id)
                order by u.created_at desc, u.id desc
                limit 1
            ) p on true
            where a.tenant_id = :tenant_id
              and a.conversation_id = :conversation_id
              and a.role = 'assistant'
            order by a.created_at desc, a.id desc
            limit 1
            """
        ),
        {"tenant_id": tenant_id, "conversation_id": conversation_id},
    ).mappings().one_or_none()
    return LastAssistantRecord(**dict(row)) if row is not None else None

def get_message(
    session: Session, tenant_id: UUID, message_id: UUID, user_id: UUID
) -> MessageRecord | None:
    """One message the caller owns, or None."""
    row = session.execute(
        text(
            """
            select m.id, m.role, m.kind, m.content, q.verdict, m.created_at, q.query_text, q.result
            from messages m
            join conversations c
                on c.id = m.conversation_id and c.tenant_id = m.tenant_id
            left join query_log q
                on q.id = m.query_log_id and q.tenant_id = m.tenant_id
            where m.tenant_id = :tenant_id
                and m.id = :message_id
                and c.user_id = :user_id
            """
        ),
        {"tenant_id": tenant_id, "message_id": message_id, "user_id": user_id},
    ).mappings().one_or_none()
    return MessageRecord(**dict(row)) if row is not None else None


def set_verdict(
    session: Session,
    tenant_id: UUID,
    message_id: UUID,
    user_id: UUID,
    verdict: str,
) -> bool:
    """confirmed/rejected for an unanswered Assumption. False means no change.

    Not the caller's message, not an Assumption, already answered, or no Query
    Log row all return False. The caller commits.
    """
    result = session.execute(
        text(
            """
            update query_log q
            set verdict = :verdict
            from messages m
            join conversations c
              on c.id = m.conversation_id and c.tenant_id = m.tenant_id
            where m.id = :message_id
              and m.tenant_id = :tenant_id
              and c.user_id = :user_id
              and q.id = m.query_log_id
              and q.tenant_id = :tenant_id
              and m.kind = 'assumption'
              and q.verdict = 'no_answer'
            """
        ),
        {
            "tenant_id": tenant_id,
            "message_id": message_id,
            "user_id": user_id,
            "verdict": verdict,
        },
    )
    return result.rowcount == 1


@dataclass(frozen=True, slots=True)
class SemanticJoin:
    """One saved join from a table to another, on matched columns."""

    to_table_id: UUID | None
    to_table: str
    from_columns: tuple[str, ...]
    to_columns: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SemanticTableRecord:
    """One Semantic Layer table with counts and a computed status."""

    id: UUID
    name: str
    meaning: str | None
    grain: str | None
    joins: tuple[SemanticJoin, ...]
    column_count: int
    columns_described: int
    status: str


def _structure_rows(
    structure: dict[str, Any],
) -> tuple[list[str], list[tuple[str, str]]]:
    """Flatten the stored structure into table names and (table, column) pairs."""
    tables = structure.get("tables", [])
    if not isinstance(tables, list):
        return [], []
    table_names: list[str] = []
    column_pairs: list[tuple[str, str]] = []
    for table in tables:
        if not isinstance(table, dict):
            continue
        raw_name = table.get("name")
        if not isinstance(raw_name, str) or not raw_name.strip():
            continue
        table_name = raw_name.strip()
        table_names.append(table_name)
        columns = table.get("columns", [])
        if not isinstance(columns, list):
            continue
        for column in columns:
            if isinstance(column, str) and column.strip():
                column_pairs.append((table_name, column.strip()))
    return table_names, column_pairs


def sync_semantic_tables(
    session: Session, tenant_id: UUID, structure: dict[str, Any]
) -> None:
    """Add rows for structure items that have none yet. Never deletes.

    Two set-based statements keep this fast: the database receives every
    missing table and column at once, not one round trip per item. The caller
    commits.
    """
    table_names, column_pairs = _structure_rows(structure)
    if table_names:
        session.execute(
            text(
                """
                insert into sl_tables (tenant_id, table_name)
                select :tenant_id, name
                from unnest(cast(:names as text[])) as name
                on conflict (tenant_id, table_name) do nothing
                """
            ),
            {"tenant_id": tenant_id, "names": table_names},
        )
    if column_pairs:
        session.execute(
            text(
                """
                insert into sl_columns
                    (tenant_id, sl_table_id, column_name, meaning)
                select :tenant_id, t.id, c.column_name, ''
                from unnest(
                    cast(:tables as text[]), cast(:columns as text[])
                ) as c(table_name, column_name)
                join sl_tables t
                  on t.tenant_id = :tenant_id
                 and t.table_name = c.table_name
                on conflict (sl_table_id, column_name) do nothing
                """
            ),
            {
                "tenant_id": tenant_id,
                "tables": [table_name for table_name, _ in column_pairs],
                "columns": [column_name for _, column_name in column_pairs],
            },
        )


def list_semantic_tables(
    session: Session, tenant_id: UUID
) -> list[SemanticTableRecord]:
    """Every table for the Tenant, with counts, joins and computed status."""
    rows = session.execute(
        text(
            """
            select t.id, t.table_name as name, t.meaning, t.grain,
                   count(c.id) as column_count,
                   count(c.id) filter (
                       where coalesce(btrim(c.meaning), '') <> ''
                   ) as columns_described
            from sl_tables t
            left join sl_columns c
              on c.sl_table_id = t.id and c.tenant_id = t.tenant_id
            where t.tenant_id = :tenant_id
            group by t.id
            order by lower(t.table_name), t.id
            """
        ),
        {"tenant_id": tenant_id},
    ).mappings().all()

    joins = _semantic_joins_by_table(session, tenant_id)

    records: list[SemanticTableRecord] = []
    for row in rows:
        meaning = row["meaning"] or ""
        grain = row["grain"] or ""
        described = (
            bool(meaning.strip())
            and bool(grain.strip())
            and row["column_count"] == row["columns_described"]
        )
        records.append(
            SemanticTableRecord(
                id=row["id"],
                name=row["name"],
                meaning=row["meaning"],
                grain=row["grain"],
                joins=tuple(joins.get(row["name"], ())),
                column_count=row["column_count"],
                columns_described=row["columns_described"],
                status="described" if described else "needs_work",
            )
        )
    return records


def _meaning_is_set(value: str | None) -> bool:
    """A meaning counts only when it has non-whitespace text."""
    return bool((value or "").strip())


def _text_or_none(value: str | None) -> str | None:
    """A blank meaning is no meaning."""
    return value if _meaning_is_set(value) else None


def load_semantic_layer(session: Session, tenant_id: UUID) -> "SemanticLayer":
    """The Tenant's Semantic Layer, shaped for the briefing.

    Two queries whatever the table count. Undescribed tables are included with
    no meaning: the AI should still know the table and its columns exist.
    """
    from app.briefing import (
        SemanticColumn,
        SemanticJoin,
        SemanticLayer,
        SemanticTable,
    )

    grouped: dict[UUID, dict[str, Any]] = {}
    for row in session.execute(
        text(
            """
            select t.id, t.table_name, t.meaning, t.grain,
                   c.column_name, c.meaning as column_meaning
            from sl_tables t
            left join sl_columns c
              on c.sl_table_id = t.id and c.tenant_id = t.tenant_id
            where t.tenant_id = :tenant_id
            order by lower(t.table_name), t.id, c.column_name
            """
        ),
        {"tenant_id": tenant_id},
    ).mappings():
        table = grouped.setdefault(
            row["id"],
            {
                "name": row["table_name"],
                "meaning": _text_or_none(row["meaning"]),
                "grain": _text_or_none(row["grain"]),
                "columns": [],
            },
        )
        if row["column_name"] is not None:
            table["columns"].append(
                SemanticColumn(
                    row["column_name"], _text_or_none(row["column_meaning"])
                )
            )

    joins = _semantic_joins_by_table(session, tenant_id)
    return SemanticLayer(
        tuple(
            SemanticTable(
                name=table["name"],
                meaning=table["meaning"],
                grain=table["grain"],
                columns=tuple(table["columns"]),
                joins=tuple(
                    SemanticJoin(
                        from_columns=join.from_columns,
                        to_table=join.to_table,
                        to_columns=join.to_columns,
                    )
                    for join in joins.get(table["name"], ())
                ),
            )
            for table in grouped.values()
        )
    )


@dataclass(frozen=True, slots=True)
class SemanticColumnRecord:
    id: UUID
    name: str
    meaning: str | None


@dataclass(frozen=True, slots=True)
class SemanticTableDetail(SemanticTableRecord):
    columns: tuple[SemanticColumnRecord, ...]


@dataclass(frozen=True, slots=True)
class SemanticJoinWrite:
    from_columns: tuple[str, ...]
    to_table: str
    to_columns: tuple[str, ...]


def _semantic_joins_by_table(
    session: Session, tenant_id: UUID, from_table: str | None = None
) -> dict[str, list[SemanticJoin]]:
    """Outgoing joins, grouped by source table. One query for one or all tables."""
    sql = """
        select r.from_table, r.to_table, r.from_columns, r.to_columns,
               target.id as to_table_id
        from sl_relationships r
        left join sl_tables target
          on target.tenant_id = r.tenant_id
         and target.table_name = r.to_table
        where r.tenant_id = :tenant_id
    """
    params: dict[str, Any] = {"tenant_id": tenant_id}
    if from_table is not None:
        sql += " and r.from_table = :from_table"
        params["from_table"] = from_table
    sql += " order by r.created_at, r.id"

    joins: dict[str, list[SemanticJoin]] = {}
    for join in session.execute(text(sql), params).mappings():
        joins.setdefault(join["from_table"], []).append(
            SemanticJoin(
                to_table_id=join["to_table_id"],
                to_table=join["to_table"],
                from_columns=tuple(join["from_columns"]),
                to_columns=tuple(join["to_columns"]),
            )
        )
    return joins


def get_semantic_table_detail(
    session: Session, tenant_id: UUID, table_id: UUID
) -> SemanticTableDetail | None:
    """One table with every column and its outgoing joins, or None."""
    row = session.execute(
        text(
            """
            select id, table_name as name, meaning, grain
            from sl_tables
            where tenant_id = :tenant_id and id = :table_id
            """
        ),
        {"tenant_id": tenant_id, "table_id": table_id},
    ).mappings().one_or_none()
    if row is None:
        return None

    columns = tuple(
        SemanticColumnRecord(
            id=column["id"],
            name=column["name"],
            meaning=column["meaning"],
        )
        for column in session.execute(
            text(
                """
                select id, column_name as name, meaning
                from sl_columns
                where tenant_id = :tenant_id and sl_table_id = :table_id
                order by column_name
                """
            ),
            {"tenant_id": tenant_id, "table_id": table_id},
        ).mappings()
    )
    joins = _semantic_joins_by_table(session, tenant_id, row["name"])
    columns_described = sum(
        1 for column in columns if _meaning_is_set(column.meaning)
    )
    described = (
        _meaning_is_set(row["meaning"])
        and _meaning_is_set(row["grain"])
        and columns_described == len(columns)
    )
    return SemanticTableDetail(
        id=row["id"],
        name=row["name"],
        meaning=row["meaning"],
        grain=row["grain"],
        joins=tuple(joins.get(row["name"], ())),
        column_count=len(columns),
        columns_described=columns_described,
        status="described" if described else "needs_work",
        columns=columns,
    )


def get_semantic_table_names(
    session: Session, tenant_id: UUID, table_ids: list[UUID]
) -> dict[UUID, str]:
    """Map table ids to names, but only inside this Tenant."""
    if not table_ids:
        return {}
    rows = session.execute(
        text(
            """
            select id, table_name
            from sl_tables
            where tenant_id = :tenant_id
              and id = any(cast(:table_ids as uuid[]))
            """
        ),
        {"tenant_id": tenant_id, "table_ids": table_ids},
    ).mappings().all()
    return {row["id"]: row["table_name"] for row in rows}


def count_kpis(session: Session, tenant_id: UUID) -> int:
    return session.execute(
        text("select count(*) from kpis where tenant_id = :tenant_id"),
        {"tenant_id": tenant_id},
    ).scalar_one()


def _semantic_table_status(
    meaning: str, grain: str, columns: list[tuple[UUID, str]]
) -> str:
    """A table is described only when it and every column carry meaning."""
    complete = _meaning_is_set(meaning) and _meaning_is_set(grain)
    if complete and all(_meaning_is_set(value) for _, value in columns):
        return "described"
    return "needs_work"


def _update_semantic_columns(
    session: Session,
    tenant_id: UUID,
    table_id: UUID,
    columns: list[tuple[UUID, str]],
) -> None:
    if not columns:
        return
    session.execute(
        text(
            """
            update sl_columns as c
            set meaning = v.meaning
            from unnest(
                cast(:column_ids as uuid[]), cast(:meanings as text[])
            ) as v(id, meaning)
            where c.tenant_id = :tenant_id
              and c.sl_table_id = :table_id
              and c.id = v.id
            """
        ),
        {
            "tenant_id": tenant_id,
            "table_id": table_id,
            "column_ids": [column_id for column_id, _ in columns],
            "meanings": [value for _, value in columns],
        },
    )


def _replace_semantic_joins(
    session: Session,
    tenant_id: UUID,
    table_name: str,
    joins: list[SemanticJoinWrite],
) -> None:
    session.execute(
        text(
            """
            delete from sl_relationships
            where tenant_id = :tenant_id and from_table = :from_table
            """
        ),
        {"tenant_id": tenant_id, "from_table": table_name},
    )
    if not joins:
        return
    session.execute(
        text(
            """
            insert into sl_relationships
                (tenant_id, from_table, from_columns, to_table, to_columns)
            select :tenant_id, :from_table,
                   j.from_columns, j.to_table, j.to_columns
            from jsonb_to_recordset(cast(:joins as jsonb))
                 as j(from_columns text[], to_table text, to_columns text[])
            """
        ),
        {
            "tenant_id": tenant_id,
            "from_table": table_name,
            "joins": json.dumps(
                [
                    {
                        "from_columns": list(join.from_columns),
                        "to_table": join.to_table,
                        "to_columns": list(join.to_columns),
                    }
                    for join in joins
                ]
            ),
        },
    )


def replace_semantic_table(
    session: Session,
    tenant_id: UUID,
    table_id: UUID,
    *,
    table_name: str,
    meaning: str,
    grain: str,
    columns: list[tuple[UUID, str]],
    joins: list[SemanticJoinWrite],
) -> None:
    """Replace one table's definition, column meanings and outgoing joins.

    Four set-based statements, all Tenant filtered. The caller commits.
    """
    status = _semantic_table_status(meaning, grain, columns)
    session.execute(
        text(
            """
            update sl_tables
            set meaning = :meaning, grain = :grain, status = :status
            where tenant_id = :tenant_id and id = :table_id
            """
        ),
        {
            "tenant_id": tenant_id,
            "table_id": table_id,
            "meaning": meaning,
            "grain": grain,
            "status": status,
        },
    )
    _update_semantic_columns(session, tenant_id, table_id, columns)
    _replace_semantic_joins(session, tenant_id, table_name, joins)


def kpi_name_taken(
    session: Session,
    tenant_id: UUID,
    name: str,
    *,
    exclude_id: UUID | None = None,
) -> bool:
    """True when another KPI in the Tenant already has this name (any case)."""
    sql = """
        select exists (
            select 1 from kpis
            where tenant_id = :tenant_id
              and lower(name) = lower(:name)
    """
    params: dict[str, Any] = {"tenant_id": tenant_id, "name": name}
    if exclude_id is not None:
        sql += " and id <> :exclude_id"
        params["exclude_id"] = exclude_id
    sql += ")"
    return session.execute(text(sql), params).scalar_one()


def get_kpi_sources(
    session: Session,
    tenant_id: UUID,
    column_ids: list[UUID],
    kpi_ids: list[UUID],
) -> dict[tuple[str, UUID], KpiSource]:
    """Only sources that exist in this Tenant. Missing ids are simply absent."""
    sources: dict[tuple[str, UUID], KpiSource] = {}
    if column_ids:
        for row in session.execute(
            text(
                """
                select id, column_name as name
                from sl_columns
                where tenant_id = :tenant_id
                  and id = any(cast(:ids as uuid[]))
                """
            ),
            {"tenant_id": tenant_id, "ids": column_ids},
        ).mappings():
            sources[("column", row["id"])] = KpiSource(
                kind="column", id=row["id"], name=row["name"]
            )
    if kpi_ids:
        for row in session.execute(
            text(
                """
                select id, name, grain
                from kpis
                where tenant_id = :tenant_id
                  and id = any(cast(:ids as uuid[]))
                """
            ),
            {"tenant_id": tenant_id, "ids": kpi_ids},
        ).mappings():
            sources[("kpi", row["id"])] = KpiSource(
                kind="kpi", id=row["id"], name=row["name"], grain=row["grain"]
            )
    return sources


def kpi_reaches(
    session: Session,
    tenant_id: UUID,
    *,
    kpi_id: UUID,
    start_ids: list[UUID],
) -> bool:
    """True when following KPI inputs from ``start_ids`` reaches ``kpi_id``.

    One recursive query; the graph never enters Python memory. ``union``
    (not ``union all``) both deduplicates and stops on any existing cycle.
    """
    if not start_ids:
        return False
    return session.execute(
        text(
            """
            with recursive reach(id) as (
                select id from kpis
                where tenant_id = :tenant_id
                  and id = any(cast(:start_ids as uuid[]))
                union
                select i.source_ref
                from kpi_inputs i
                join reach r on i.kpi_id = r.id
                where i.tenant_id = :tenant_id
                  and i.source_type = 'kpi'
            )
            select exists (select 1 from reach where id = :kpi_id)
            """
        ),
        {
            "tenant_id": tenant_id,
            "start_ids": start_ids,
            "kpi_id": kpi_id,
        },
    ).scalar_one()


def _insert_kpi_children(
    session: Session,
    tenant_id: UUID,
    kpi_id: UUID,
    definition: KpiDefinition,
) -> None:
    """Inputs and rules in two set-based inserts, keeping their order."""
    if definition.inputs:
        session.execute(
            text(
                """
                insert into kpi_inputs
                    (tenant_id, kpi_id, source_type, source_ref, label, created_at)
                select :tenant_id, :kpi_id, v.source_type, v.source_ref, v.label,
                       now() + (v.ord * interval '1 microsecond')
                from unnest(
                    cast(:source_types as text[]),
                    cast(:source_refs as uuid[]),
                    cast(:labels as text[])
                ) with ordinality as v(source_type, source_ref, label, ord)
                """
            ),
            {
                "tenant_id": tenant_id,
                "kpi_id": kpi_id,
                "source_types": [item.source_type for item in definition.inputs],
                "source_refs": [item.source_ref for item in definition.inputs],
                "labels": [item.label for item in definition.inputs],
            },
        )
    if definition.rules:
        session.execute(
            text(
                """
                insert into kpi_rules (tenant_id, kpi_id, rule, created_at)
                select :tenant_id, :kpi_id, r.rule,
                       now() + (r.ord * interval '1 microsecond')
                from unnest(cast(:rules as text[]))
                     with ordinality as r(rule, ord)
                """
            ),
            {
                "tenant_id": tenant_id,
                "kpi_id": kpi_id,
                "rules": list(definition.rules),
            },
        )


def create_kpi(
    session: Session, tenant_id: UUID, definition: KpiDefinition
) -> UUID:
    """Insert one KPI and its children. Three statements; the caller commits."""
    kpi_id = session.execute(
        text(
            """
            insert into kpis
                (tenant_id, name, also_called, description, grain,
                 time_column, formula, default_period_days, unit)
            values
                (:tenant_id, :name, :also_called, :description, :grain,
                 :time_column, :formula, :default_period_days, :unit)
            returning id
            """
        ),
        {
            "tenant_id": tenant_id,
            "name": definition.name,
            "also_called": definition.also_called,
            "description": definition.description,
            "grain": definition.grain,
            "time_column": definition.time_column,
            "formula": definition.formula,
            "default_period_days": definition.default_period_days,
            "unit": definition.unit,
        },
    ).scalar_one()
    _insert_kpi_children(session, tenant_id, kpi_id, definition)
    return kpi_id


def replace_kpi(
    session: Session,
    tenant_id: UUID,
    kpi_id: UUID,
    definition: KpiDefinition,
) -> bool:
    """Replace one KPI and its children. Five statements; the caller commits."""
    result = session.execute(
        text(
            """
            update kpis
            set name = :name, also_called = :also_called,
                description = :description, grain = :grain,
                time_column = :time_column, formula = :formula,
                default_period_days = :default_period_days, unit = :unit
            where tenant_id = :tenant_id and id = :kpi_id
            """
        ),
        {
            "tenant_id": tenant_id,
            "kpi_id": kpi_id,
            "name": definition.name,
            "also_called": definition.also_called,
            "description": definition.description,
            "grain": definition.grain,
            "time_column": definition.time_column,
            "formula": definition.formula,
            "default_period_days": definition.default_period_days,
            "unit": definition.unit,
        },
    )
    if result.rowcount == 0:
        return False
    session.execute(
        text(
            "delete from kpi_inputs "
            "where tenant_id = :tenant_id and kpi_id = :kpi_id"
        ),
        {"tenant_id": tenant_id, "kpi_id": kpi_id},
    )
    session.execute(
        text(
            "delete from kpi_rules "
            "where tenant_id = :tenant_id and kpi_id = :kpi_id"
        ),
        {"tenant_id": tenant_id, "kpi_id": kpi_id},
    )
    _insert_kpi_children(session, tenant_id, kpi_id, definition)
    return True


@dataclass(frozen=True, slots=True)
class KpiInputRecord:
    id: UUID
    source_type: str
    source_ref: UUID
    label: str
    source_name: str


@dataclass(frozen=True, slots=True)
class KpiDetailRecord:
    id: UUID
    name: str
    also_called: str | None
    description: str | None
    grain: str
    time_column: str
    formula: str
    default_period_days: int | None
    unit: str | None
    inputs: tuple[KpiInputRecord, ...]
    rules: tuple[str, ...]


_INPUT_SOURCE_JOIN = """
    from kpi_inputs i
    left join sl_columns c
      on i.source_type = 'column'
     and c.tenant_id = i.tenant_id
     and c.id = i.source_ref
    left join kpis k
      on i.source_type = 'kpi'
     and k.tenant_id = i.tenant_id
     and k.id = i.source_ref
"""


def get_kpi_detail(
    session: Session, tenant_id: UUID, kpi_id: UUID
) -> KpiDetailRecord | None:
    """One KPI with its inputs (and source names) and rules, or None."""
    row = session.execute(
        text(
            """
            select id, name, also_called, description, grain, time_column,
                   formula, default_period_days, unit
            from kpis
            where tenant_id = :tenant_id and id = :kpi_id
            """
        ),
        {"tenant_id": tenant_id, "kpi_id": kpi_id},
    ).mappings().one_or_none()
    if row is None:
        return None

    inputs = tuple(
        KpiInputRecord(
            id=item["id"],
            source_type=item["source_type"],
            source_ref=item["source_ref"],
            label=item["label"],
            source_name=item["source_name"] or "",
        )
        for item in session.execute(
            text(
                """
                select i.id, i.source_type, i.source_ref, i.label,
                       coalesce(c.column_name, k.name, '') as source_name
                """
                + _INPUT_SOURCE_JOIN
                + """
                where i.tenant_id = :tenant_id and i.kpi_id = :kpi_id
                order by i.created_at, i.id
                """
            ),
            {"tenant_id": tenant_id, "kpi_id": kpi_id},
        ).mappings()
    )
    rules = tuple(
        session.execute(
            text(
                """
                select rule from kpi_rules
                where tenant_id = :tenant_id and kpi_id = :kpi_id
                order by created_at, id
                """
            ),
            {"tenant_id": tenant_id, "kpi_id": kpi_id},
        ).scalars()
    )
    return KpiDetailRecord(
        id=row["id"],
        name=row["name"],
        also_called=row["also_called"],
        description=row["description"],
        grain=row["grain"],
        time_column=row["time_column"],
        formula=row["formula"],
        default_period_days=row["default_period_days"],
        unit=row["unit"],
        inputs=inputs,
        rules=rules,
    )


def kpi_dependents(
    session: Session, tenant_id: UUID, kpi_id: UUID
) -> list[str]:
    """Names of the KPIs that use this one. Tenant filtered in the SQL."""
    return list(
        session.execute(
            text(
                """
                select distinct k.name
                from kpi_inputs i
                join kpis k
                  on k.tenant_id = i.tenant_id
                 and k.id = i.kpi_id
                where i.tenant_id = :tenant_id
                  and i.source_type = 'kpi'
                  and i.source_ref = :kpi_id
                order by k.name
                """
            ),
            {"tenant_id": tenant_id, "kpi_id": kpi_id},
        ).scalars()
    )


def delete_kpi(session: Session, tenant_id: UUID, kpi_id: UUID) -> bool:
    """Delete one KPI; its inputs and rules cascade. The caller commits."""
    result = session.execute(
        text("delete from kpis where tenant_id = :tenant_id and id = :kpi_id"),
        {"tenant_id": tenant_id, "kpi_id": kpi_id},
    )
    return result.rowcount == 1


@dataclass(frozen=True, slots=True)
class WorkbookColumnRecord:
    """One column meaning as the workbook sees it."""

    table: str
    column: str
    meaning: str | None


def list_workbook_columns(
    session: Session, tenant_id: UUID
) -> list[WorkbookColumnRecord]:
    """Every column meaning, ordered by table then column. Tenant filtered."""
    rows = session.execute(
        text(
            """
            select t.table_name, c.column_name, c.meaning
            from sl_columns c
            join sl_tables t
              on t.tenant_id = c.tenant_id
             and t.id = c.sl_table_id
            where c.tenant_id = :tenant_id
            order by lower(t.table_name), t.id, c.column_name
            """
        ),
        {"tenant_id": tenant_id},
    ).mappings()
    return [
        WorkbookColumnRecord(
            table=row["table_name"],
            column=row["column_name"],
            meaning=row["meaning"],
        )
        for row in rows
    ]


def _kpi_input_map(
    session: Session, tenant_id: UUID
) -> dict[UUID, list[KpiInputRecord]]:
    """Inputs grouped by KPI, with the workbook Source name resolved."""
    inputs: dict[UUID, list[KpiInputRecord]] = {}
    for item in session.execute(
        text(
            """
            select i.kpi_id, i.id, i.source_type, i.source_ref, i.label,
                   coalesce(
                       t.table_name || '.' || c.column_name,
                       k.name,
                       ''
                   ) as source_name
            from kpi_inputs i
            left join sl_columns c
              on i.source_type = 'column'
             and c.tenant_id = i.tenant_id
             and c.id = i.source_ref
            left join sl_tables t
              on t.tenant_id = c.tenant_id
             and t.id = c.sl_table_id
            left join kpis k
              on i.source_type = 'kpi'
             and k.tenant_id = i.tenant_id
             and k.id = i.source_ref
            where i.tenant_id = :tenant_id
            order by i.created_at, i.id
            """
        ),
        {"tenant_id": tenant_id},
    ).mappings():
        inputs.setdefault(item["kpi_id"], []).append(
            KpiInputRecord(
                id=item["id"],
                source_type=item["source_type"],
                source_ref=item["source_ref"],
                label=item["label"],
                source_name=item["source_name"],
            )
        )
    return inputs


def _kpi_rule_map(session: Session, tenant_id: UUID) -> dict[UUID, list[str]]:
    """Rules grouped by KPI, in their saved order."""
    rules: dict[UUID, list[str]] = {}
    for item in session.execute(
        text(
            """
            select kpi_id, rule
            from kpi_rules
            where tenant_id = :tenant_id
            order by created_at, id
            """
        ),
        {"tenant_id": tenant_id},
    ).mappings():
        rules.setdefault(item["kpi_id"], []).append(item["rule"])
    return rules


def list_kpi_export_details(
    session: Session, tenant_id: UUID
) -> list[KpiDetailRecord]:
    """Every KPI with inputs and rules, shaped for the workbook.

    Three queries whatever the KPI count. ``source_name`` is the workbook
    Source: ``table.column`` for a column input, the KPI name otherwise.
    """
    rows = session.execute(
        text(
            """
            select id, name, also_called, description, grain, time_column,
                   formula, default_period_days, unit
            from kpis
            where tenant_id = :tenant_id
            order by lower(name)
            """
        ),
        {"tenant_id": tenant_id},
    ).mappings().all()
    inputs = _kpi_input_map(session, tenant_id)
    rules = _kpi_rule_map(session, tenant_id)

    return [
        KpiDetailRecord(
            id=row["id"],
            name=row["name"],
            also_called=row["also_called"],
            description=row["description"],
            grain=row["grain"],
            time_column=row["time_column"],
            formula=row["formula"],
            default_period_days=row["default_period_days"],
            unit=row["unit"],
            inputs=tuple(inputs.get(row["id"], ())),
            rules=tuple(rules.get(row["id"], ())),
        )
        for row in rows
    ]


def _apply_workbook_tables(
    session: Session, tenant_id: UUID, tables: list[WorkbookTable]
) -> None:
    """Update each table's meaning and grain in one statement."""
    if not tables:
        return
    session.execute(
        text(
            """
            update sl_tables t
            set meaning = v.meaning, grain = v.grain
            from unnest(
                cast(:names as text[]),
                cast(:meanings as text[]),
                cast(:grains as text[])
            ) as v(name, meaning, grain)
            where t.tenant_id = :tenant_id
              and t.table_name = v.name
            """
        ),
        {
            "tenant_id": tenant_id,
            "names": [item.name for item in tables],
            "meanings": [item.meaning for item in tables],
            "grains": [item.grain for item in tables],
        },
    )


def _apply_workbook_columns(
    session: Session, tenant_id: UUID, columns: list[WorkbookColumn]
) -> None:
    """Update each column's meaning in one statement."""
    if not columns:
        return
    session.execute(
        text(
            """
            update sl_columns c
            set meaning = v.meaning
            from unnest(
                cast(:tables as text[]),
                cast(:columns as text[]),
                cast(:meanings as text[])
            ) as v(table_name, column_name, meaning)
            join sl_tables t
              on t.tenant_id = :tenant_id
             and t.table_name = v.table_name
            where c.tenant_id = :tenant_id
              and c.sl_table_id = t.id
              and c.column_name = v.column_name
            """
        ),
        {
            "tenant_id": tenant_id,
            "tables": [item.table for item in columns],
            "columns": [item.column for item in columns],
            "meanings": [item.meaning for item in columns],
        },
    )


def _apply_workbook_relationships(
    session: Session, tenant_id: UUID, relationships: list[WorkbookRelationship]
) -> None:
    """Replace all relationships. Only called when the sheet was present."""
    session.execute(
        text("delete from sl_relationships where tenant_id = :tenant_id"),
        {"tenant_id": tenant_id},
    )
    if not relationships:
        return
    session.execute(
        text(
            """
            insert into sl_relationships
                (tenant_id, from_table, from_columns, to_table, to_columns)
            select :tenant_id, r.from_table, r.from_columns,
                   r.to_table, r.to_columns
            from jsonb_to_recordset(cast(:rows as jsonb))
                 as r(from_table text, from_columns text[],
                      to_table text, to_columns text[])
            """
        ),
        {
            "tenant_id": tenant_id,
            "rows": json.dumps(
                [
                    {
                        "from_table": item.from_table,
                        "from_columns": list(item.from_columns),
                        "to_table": item.to_table,
                        "to_columns": list(item.to_columns),
                    }
                    for item in relationships
                ]
            ),
        },
    )


def _upsert_workbook_kpis(
    session: Session, tenant_id: UUID, kpis: list[WorkbookKpi]
) -> dict[str, UUID]:
    """Insert or update KPIs by name, then map casefolded name → id."""
    payload = [
        {
            "name": item.name,
            "also_called": item.also_called,
            "description": item.description,
            "grain": item.grain,
            "time_column": item.time_column,
            "formula": item.formula,
            "default_period_days": item.default_period_days,
            "unit": item.unit,
        }
        for item in kpis
    ]
    session.execute(
        text(
            """
            update kpis k
            set name = v.name, also_called = v.also_called,
                description = v.description, grain = v.grain,
                time_column = v.time_column, formula = v.formula,
                default_period_days = v.default_period_days,
                unit = v.unit
            from jsonb_to_recordset(cast(:rows as jsonb))
                 as v(name text, also_called text, description text,
                      grain text, time_column text, formula text,
                      default_period_days integer, unit text)
            where k.tenant_id = :tenant_id
              and lower(k.name) = lower(v.name)
            """
        ),
        {"tenant_id": tenant_id, "rows": json.dumps(payload)},
    )
    session.execute(
        text(
            """
            insert into kpis
                (tenant_id, name, also_called, description, grain,
                 time_column, formula, default_period_days, unit)
            select :tenant_id, v.name, v.also_called, v.description,
                   v.grain, v.time_column, v.formula,
                   v.default_period_days, v.unit
            from jsonb_to_recordset(cast(:rows as jsonb))
                 as v(name text, also_called text, description text,
                      grain text, time_column text, formula text,
                      default_period_days integer, unit text)
            where not exists (
                select 1 from kpis k
                where k.tenant_id = :tenant_id
                  and lower(k.name) = lower(v.name)
            )
            """
        ),
        {"tenant_id": tenant_id, "rows": json.dumps(payload)},
    )
    return {
        row["name"].casefold(): row["id"]
        for row in session.execute(
            text("select id, name from kpis where tenant_id = :tenant_id"),
            {"tenant_id": tenant_id},
        ).mappings()
    }


def _workbook_column_ids(
    session: Session, tenant_id: UUID
) -> dict[tuple[str, str], UUID]:
    """Map (table name, column name) → column id for the Tenant."""
    return {
        (row["table_name"], row["column_name"]): row["id"]
        for row in session.execute(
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
            {"tenant_id": tenant_id},
        ).mappings()
    }


def _workbook_kpi_children(
    kpis: list[WorkbookKpi],
    kpi_ids: dict[str, UUID],
    column_ids: dict[tuple[str, str], UUID],
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """Resolve input source names to ids and build insert rows."""
    inputs: list[dict[str, object]] = []
    rules: list[dict[str, object]] = []
    for kpi in kpis:
        kpi_id = kpi_ids[kpi.name.casefold()]
        for index, item in enumerate(kpi.inputs):
            if item.source_type == "column":
                table_name, _, column_name = item.source.rpartition(".")
                source_ref = column_ids[(table_name, column_name)]
            else:
                source_ref = kpi_ids[item.source.casefold()]
            inputs.append(
                {
                    "kpi_id": str(kpi_id),
                    "source_type": item.source_type,
                    "source_ref": str(source_ref),
                    "label": item.label,
                    "ord": index,
                }
            )
        for index, rule in enumerate(kpi.rules):
            rules.append(
                {"kpi_id": str(kpi_id), "rule": rule, "ord": index}
            )
    return inputs, rules


def _insert_workbook_kpi_inputs(
    session: Session, tenant_id: UUID, rows: list[dict[str, object]]
) -> None:
    if not rows:
        return
    session.execute(
        text(
            """
            insert into kpi_inputs
                (tenant_id, kpi_id, source_type, source_ref,
                 label, created_at)
            select :tenant_id, v.kpi_id, v.source_type,
                   v.source_ref, v.label,
                   now() + (v.ord * interval '1 microsecond')
            from jsonb_to_recordset(cast(:rows as jsonb))
                 as v(kpi_id uuid, source_type text,
                      source_ref uuid, label text, ord int)
            """
        ),
        {"tenant_id": tenant_id, "rows": json.dumps(rows)},
    )


def _insert_workbook_kpi_rules(
    session: Session, tenant_id: UUID, rows: list[dict[str, object]]
) -> None:
    if not rows:
        return
    session.execute(
        text(
            """
            insert into kpi_rules
                (tenant_id, kpi_id, rule, created_at)
            select :tenant_id, v.kpi_id, v.rule,
                   now() + (v.ord * interval '1 microsecond')
            from jsonb_to_recordset(cast(:rows as jsonb))
                 as v(kpi_id uuid, rule text, ord int)
            """
        ),
        {"tenant_id": tenant_id, "rows": json.dumps(rows)},
    )


def _delete_workbook_kpi_children(
    session: Session, tenant_id: UUID, kpi_ids: list[UUID]
) -> None:
    """Clear the inputs and rules of every KPI present in the workbook."""
    params = {"tenant_id": tenant_id, "ids": kpi_ids}
    session.execute(
        text(
            "delete from kpi_inputs "
            "where tenant_id = :tenant_id "
            "and kpi_id = any(cast(:ids as uuid[]))"
        ),
        params,
    )
    session.execute(
        text(
            "delete from kpi_rules "
            "where tenant_id = :tenant_id "
            "and kpi_id = any(cast(:ids as uuid[]))"
        ),
        params,
    )


def _apply_workbook_kpis(
    session: Session, tenant_id: UUID, kpis: list[WorkbookKpi]
) -> None:
    """Upsert KPIs, then replace their inputs and rules."""
    if not kpis:
        return
    kpi_ids = _upsert_workbook_kpis(session, tenant_id, kpis)
    workbook_ids = list({kpi_ids[kpi.name.casefold()] for kpi in kpis})
    _delete_workbook_kpi_children(session, tenant_id, workbook_ids)
    inputs, rules = _workbook_kpi_children(
        kpis, kpi_ids, _workbook_column_ids(session, tenant_id)
    )
    _insert_workbook_kpi_inputs(session, tenant_id, inputs)
    _insert_workbook_kpi_rules(session, tenant_id, rules)


def _refresh_semantic_status(session: Session, tenant_id: UUID) -> None:
    """Mark each table described only when it and all its columns have meaning."""
    session.execute(
        text(
            """
            update sl_tables t
            set status = case
                when coalesce(btrim(t.meaning), '') <> ''
                 and coalesce(btrim(t.grain), '') <> ''
                 and not exists (
                     select 1 from sl_columns c
                     where c.tenant_id = t.tenant_id
                       and c.sl_table_id = t.id
                       and coalesce(btrim(c.meaning), '') = ''
                 )
                then 'described'
                else 'needs_work'
            end
            where t.tenant_id = :tenant_id
            """
        ),
        {"tenant_id": tenant_id},
    )


def apply_workbook(
    session: Session, tenant_id: UUID, data: WorkbookImport
) -> None:
    """Apply a validated workbook in one transaction. The caller commits."""
    _apply_workbook_tables(session, tenant_id, data.tables)
    _apply_workbook_columns(session, tenant_id, data.columns)
    if data.has_relationships_sheet:
        _apply_workbook_relationships(session, tenant_id, data.relationships)
    _apply_workbook_kpis(session, tenant_id, data.kpis)
    _refresh_semantic_status(session, tenant_id)


@dataclass(frozen=True, slots=True)
class DatasetSource:
    """The Query Log values a saved Result Table contributes to a Dataset."""

    question: str
    query_template: str
    period_days: int
    query_text: str


@dataclass(frozen=True, slots=True)
class DatasetCreated:
    """One new Dataset row, shaped for the API response."""

    id: UUID
    name: str
    question: str
    period_days: int
    created_at: datetime


def get_saveable_result(
    session: Session, tenant_id: UUID, message_id: UUID, user_id: UUID
) -> DatasetSource | None:
    """The Query Log row behind one of the caller's answers, if saveable.

    Tenant and owner filters are in the SQL. Clarifications, failed Questions
    and messages without a reusable template are not saveable.
    """
    row = session.execute(
        text(
            """
            select q.question, q.query_template, q.period_days, q.query_text
            from messages m
            join conversations c
              on c.id = m.conversation_id and c.tenant_id = m.tenant_id
            join query_log q
              on q.id = m.query_log_id and q.tenant_id = m.tenant_id
            where m.tenant_id = :tenant_id
              and m.id = :message_id
              and c.user_id = :user_id
              and m.kind in ('assumption', 'kpi_note')
              and q.query_template is not null
              and q.period_days is not null
              and q.query_text is not null
            """
        ),
        {"tenant_id": tenant_id, "message_id": message_id, "user_id": user_id},
    ).mappings().one_or_none()
    return DatasetSource(**dict(row)) if row is not None else None


def create_dataset(
    session: Session,
    tenant_id: UUID,
    *,
    user_id: UUID,
    name: str,
    source: DatasetSource,
    source_message_id: UUID,
) -> DatasetCreated | None:
    """Insert one Dataset, or None when this User already used the name.

    The existing case-insensitive unique index decides the race atomically.
    The caller commits.
    """
    row = session.execute(
        text(
            """
            insert into datasets
                (tenant_id, user_id, name, question, query_template,
                 period_days, query_text, source_message_id)
            values
                (:tenant_id, :user_id, :name, :question, :query_template,
                 :period_days, :query_text, :source_message_id)
            on conflict (user_id, lower(name)) do nothing
            returning id, name, question, period_days, created_at
            """
        ),
        {
            "tenant_id": tenant_id,
            "user_id": user_id,
            "name": name,
            "question": source.question,
            "query_template": source.query_template,
            "period_days": source.period_days,
            "query_text": source.query_text,
            "source_message_id": source_message_id,
        },
    ).mappings().one_or_none()
    return DatasetCreated(**dict(row)) if row is not None else None


@dataclass(frozen=True, slots=True)
class DatasetSummary:
    """One row of the Datasets list."""

    id: UUID
    name: str
    question: str
    period_days: int
    created_at: datetime
    used_in: int
    chart_names: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class DatasetChartUsage:
    """One Chart that uses a Dataset and the Dashboards it is on."""

    id: UUID
    name: str
    dashboards: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class DatasetDetail:
    """One Dataset with its template and where it is used."""

    id: UUID
    name: str
    question: str
    period_days: int
    created_at: datetime
    query_template: str
    charts: tuple[DatasetChartUsage, ...]


def list_datasets(
    session: Session, tenant_id: UUID, user_id: UUID, search: str | None
) -> list[DatasetSummary]:
    """The caller's Datasets, newest first, with their Chart names."""
    search = search.strip() if search else None
    conditions = ["d.tenant_id = :tenant_id", "d.user_id = :user_id"]
    params: dict[str, Any] = {"tenant_id": tenant_id, "user_id": user_id}
    if search:
        conditions.append("(d.name ilike :pattern or d.question ilike :pattern)")
        params["pattern"] = f"%{search}%"

    rows = session.execute(
        text(
            """
            select d.id, d.name, d.question, d.period_days, d.created_at,
                   count(c.id) as used_in,
                   coalesce(
                       array_agg(c.name order by lower(c.name), c.id)
                           filter (where c.id is not null),
                       '{}'
                   ) as chart_names
            from datasets d
            left join charts c
              on c.dataset_id = d.id and c.tenant_id = d.tenant_id
            where """
            + " and ".join(conditions)
            + """
            group by d.id
            order by d.created_at desc, d.id desc
            """
        ),
        params,
    ).mappings().all()
    return [
        DatasetSummary(
            id=row["id"],
            name=row["name"],
            question=row["question"],
            period_days=row["period_days"],
            created_at=row["created_at"],
            used_in=row["used_in"],
            chart_names=tuple(row["chart_names"]),
        )
        for row in rows
    ]


def _dataset_charts(
    session: Session, tenant_id: UUID, dataset_id: UUID
) -> tuple[DatasetChartUsage, ...]:
    rows = session.execute(
        text(
            """
            select c.id, c.name,
                   coalesce(
                       array_agg(d.name order by lower(d.name), d.id)
                           filter (where d.id is not null),
                       '{}'
                   ) as dashboards
            from charts c
            left join dashboard_items di
              on di.chart_id = c.id and di.tenant_id = c.tenant_id
            left join dashboards d
              on d.id = di.dashboard_id and d.tenant_id = di.tenant_id
            where c.tenant_id = :tenant_id and c.dataset_id = :dataset_id
            group by c.id, c.name
            order by lower(c.name), c.id
            """
        ),
        {"tenant_id": tenant_id, "dataset_id": dataset_id},
    ).mappings().all()
    return tuple(
        DatasetChartUsage(
            id=row["id"], name=row["name"], dashboards=tuple(row["dashboards"])
        )
        for row in rows
    )


def get_dataset_detail(
    session: Session, tenant_id: UUID, dataset_id: UUID, user_id: UUID
) -> DatasetDetail | None:
    """One of the caller's Datasets with its template, or None."""
    row = session.execute(
        text(
            """
            select id, name, question, period_days, created_at, query_template
            from datasets
            where tenant_id = :tenant_id
              and id = :dataset_id
              and user_id = :user_id
            """
        ),
        {
            "tenant_id": tenant_id,
            "dataset_id": dataset_id,
            "user_id": user_id,
        },
    ).mappings().one_or_none()
    if row is None:
        return None
    return DatasetDetail(
        id=row["id"],
        name=row["name"],
        question=row["question"],
        period_days=row["period_days"],
        created_at=row["created_at"],
        query_template=row["query_template"],
        charts=_dataset_charts(session, tenant_id, dataset_id),
    )


def dataset_name_taken(
    session: Session,
    tenant_id: UUID,
    user_id: UUID,
    name: str,
    *,
    exclude_id: UUID | None = None,
) -> bool:
    """Whether this User already has a Dataset with this name, ignoring case."""
    sql = (
        "select 1 from datasets "
        "where tenant_id = :tenant_id and user_id = :user_id "
        "and lower(name) = lower(:name)"
    )
    params: dict[str, object] = {
        "tenant_id": tenant_id,
        "user_id": user_id,
        "name": name,
    }
    if exclude_id is not None:
        sql += " and id <> :exclude_id"
        params["exclude_id"] = exclude_id
    return (
        session.execute(text(sql + " limit 1"), params).scalar_one_or_none()
        is not None
    )


def rename_dataset(
    session: Session,
    tenant_id: UUID,
    dataset_id: UUID,
    user_id: UUID,
    name: str,
) -> bool:
    """Rename one of the caller's Datasets. False means no matching row."""
    result = session.execute(
        text(
            """
            update datasets
            set name = :name
            where tenant_id = :tenant_id
              and id = :dataset_id
              and user_id = :user_id
            """
        ),
        {
            "tenant_id": tenant_id,
            "dataset_id": dataset_id,
            "user_id": user_id,
            "name": name,
        },
    )
    return result.rowcount == 1


def record_dataset_query_text(
    session: Session,
    tenant_id: UUID,
    dataset_id: UUID,
    user_id: UUID,
    query_text: str,
) -> None:
    """Keep the last executed text for debugging. Never returned to a User."""
    session.execute(
        text(
            """
            update datasets
            set query_text = :query_text
            where tenant_id = :tenant_id
              and id = :dataset_id
              and user_id = :user_id
            """
        ),
        {
            "tenant_id": tenant_id,
            "dataset_id": dataset_id,
            "user_id": user_id,
            "query_text": query_text,
        },
    )


def delete_dataset(
    session: Session, tenant_id: UUID, dataset_id: UUID, user_id: UUID
) -> bool:
    """Delete one of the caller's unused Datasets. False means no row."""
    result = session.execute(
        text(
            """
            delete from datasets
            where tenant_id = :tenant_id
              and id = :dataset_id
              and user_id = :user_id
            """
        ),
        {
            "tenant_id": tenant_id,
            "dataset_id": dataset_id,
            "user_id": user_id,
        },
    )
    return result.rowcount == 1

@dataclass(frozen=True, slots=True)
class ChartSummary:
    """One Chart in the gallery, with the Dataset name and Dashboards."""

    id: UUID
    name: str
    dataset_id: UUID
    dataset_name: str
    chart_type: str
    dashboards: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ChartDetail:
    """One Chart with its full configuration."""

    id: UUID
    name: str
    dataset_id: UUID
    dataset_name: str
    config: dict[str, Any]
    dashboards: tuple[str, ...]


_CHART_SELECT = """
    select c.id, c.name, c.dataset_id, d.name as dataset_name,
           c.chart_config, c.chart_config->>'type' as chart_type,
           coalesce(
               array_agg(db.name order by lower(db.name), db.id)
                   filter (where db.id is not null),
               '{}'
           ) as dashboards
    from charts c
    join datasets d
      on d.id = c.dataset_id and d.tenant_id = c.tenant_id
    left join dashboard_items di
      on di.chart_id = c.id and di.tenant_id = c.tenant_id
    left join dashboards db
      on db.id = di.dashboard_id and db.tenant_id = di.tenant_id
"""


def list_charts(
    session: Session, tenant_id: UUID, user_id: UUID
) -> list[ChartSummary]:
    """The caller's Charts, newest first, each with its Dashboards."""
    rows = session.execute(
        text(
            _CHART_SELECT
            + """
            where c.tenant_id = :tenant_id and c.user_id = :user_id
            group by c.id, d.name
            order by c.created_at desc, c.id desc
            """
        ),
        {"tenant_id": tenant_id, "user_id": user_id},
    ).mappings().all()
    return [
        ChartSummary(
            id=row["id"],
            name=row["name"],
            dataset_id=row["dataset_id"],
            dataset_name=row["dataset_name"],
            chart_type=row["chart_type"],
            dashboards=tuple(row["dashboards"]),
        )
        for row in rows
    ]


def get_chart(
    session: Session, tenant_id: UUID, chart_id: UUID, user_id: UUID
) -> ChartDetail | None:
    """One of the caller's Charts, or None."""
    row = session.execute(
        text(
            _CHART_SELECT
            + """
            where c.tenant_id = :tenant_id
              and c.user_id = :user_id
              and c.id = :chart_id
            group by c.id, d.name
            """
        ),
        {"tenant_id": tenant_id, "user_id": user_id, "chart_id": chart_id},
    ).mappings().one_or_none()
    if row is None:
        return None
    return ChartDetail(
        id=row["id"],
        name=row["name"],
        dataset_id=row["dataset_id"],
        dataset_name=row["dataset_name"],
        config=row["chart_config"],
        dashboards=tuple(row["dashboards"]),
    )


def chart_name_taken(
    session: Session,
    tenant_id: UUID,
    user_id: UUID,
    name: str,
    *,
    exclude_id: UUID | None = None,
) -> bool:
    """Whether this User already has a Chart with this name, ignoring case."""
    sql = (
        "select 1 from charts "
        "where tenant_id = :tenant_id and user_id = :user_id "
        "and lower(name) = lower(:name)"
    )
    params: dict[str, object] = {
        "tenant_id": tenant_id,
        "user_id": user_id,
        "name": name,
    }
    if exclude_id is not None:
        sql += " and id <> :exclude_id"
        params["exclude_id"] = exclude_id
    return (
        session.execute(text(sql + " limit 1"), params).scalar_one_or_none()
        is not None
    )


def create_chart(
    session: Session,
    tenant_id: UUID,
    *,
    user_id: UUID,
    dataset_id: UUID,
    name: str,
    config: dict[str, Any],
) -> UUID | None:
    """Insert one Chart, or None when this User already used the name."""
    row = session.execute(
        text(
            """
            insert into charts
                (tenant_id, user_id, dataset_id, name, chart_config)
            values
                (:tenant_id, :user_id, :dataset_id, :name,
                 cast(:config as jsonb))
            on conflict (user_id, lower(name)) do nothing
            returning id
            """
        ),
        {
            "tenant_id": tenant_id,
            "user_id": user_id,
            "dataset_id": dataset_id,
            "name": name,
            "config": json.dumps(config),
        },
    ).scalar_one_or_none()
    return row


def update_chart(
    session: Session,
    tenant_id: UUID,
    chart_id: UUID,
    user_id: UUID,
    *,
    dataset_id: UUID,
    name: str,
    config: dict[str, Any],
) -> bool:
    """Update one of the caller's Charts. False means no matching row."""
    result = session.execute(
        text(
            """
            update charts
            set dataset_id = :dataset_id,
                name = :name,
                chart_config = cast(:config as jsonb)
            where tenant_id = :tenant_id
              and user_id = :user_id
              and id = :chart_id
            """
        ),
        {
            "tenant_id": tenant_id,
            "user_id": user_id,
            "chart_id": chart_id,
            "dataset_id": dataset_id,
            "name": name,
            "config": json.dumps(config),
        },
    )
    return result.rowcount == 1


def delete_chart(
    session: Session, tenant_id: UUID, chart_id: UUID, user_id: UUID
) -> bool:
    """Delete one of the caller's Charts, closing gaps its items left."""
    dashboards = session.execute(
        text(
            "select distinct dashboard_id from dashboard_items "
            "where tenant_id = :tenant_id and chart_id = :chart_id"
        ),
        {"tenant_id": tenant_id, "chart_id": chart_id},
    ).scalars().all()
    session.execute(
        text(
            "delete from dashboard_items "
            "where tenant_id = :tenant_id and chart_id = :chart_id"
        ),
        {"tenant_id": tenant_id, "chart_id": chart_id},
    )
    for dashboard_id in dashboards:
        session.execute(
            text(
                """
                update dashboard_items i set position = ranked.position
                from (
                    select id,
                           row_number() over (
                               order by position, created_at, id
                           ) - 1 as position
                    from dashboard_items
                    where tenant_id = :tenant_id
                      and dashboard_id = :dashboard_id
                ) ranked
                where i.id = ranked.id
                """
            ),
            {"tenant_id": tenant_id, "dashboard_id": dashboard_id},
        )
        session.execute(
            text(
                "update dashboards set updated_at = now() "
                "where tenant_id = :tenant_id and id = :dashboard_id"
            ),
            {"tenant_id": tenant_id, "dashboard_id": dashboard_id},
        )
    result = session.execute(
        text(
            """
            delete from charts
            where tenant_id = :tenant_id
              and user_id = :user_id
              and id = :chart_id
            """
        ),
        {"tenant_id": tenant_id, "user_id": user_id, "chart_id": chart_id},
    )
    return result.rowcount == 1

# Widths map to a 12-column grid: quarter=3, third=4, half=6, full=12.
_DEFAULT_WIDTH = (
    "case when c.chart_config->>'type' = 'single_number' "
    "then 'quarter' else 'half' end"
)


@dataclass(frozen=True, slots=True)
class DashboardSummary:
    """One Dashboard tab: name, when it changed, and its Chart count."""

    id: UUID
    name: str
    updated_at: datetime
    chart_count: int


@dataclass(frozen=True, slots=True)
class DashboardItem:
    """One Chart placed on a Dashboard, in display order."""

    id: UUID
    chart_id: UUID
    chart_name: str
    chart_type: str
    dataset_name: str
    width: str
    position: int
    period_days: int


@dataclass(frozen=True, slots=True)
class DashboardDetail:
    """One private Dashboard with its ordered items."""

    id: UUID
    name: str
    updated_at: datetime
    items: tuple[DashboardItem, ...]


def list_dashboards(
    session: Session, tenant_id: UUID, user_id: UUID
) -> list[DashboardSummary]:
    """The caller's Dashboards, oldest first, each with its Chart count."""
    rows = session.execute(
        text(
            """
            select d.id, d.name, d.updated_at, count(i.id) as chart_count
            from dashboards d
            left join dashboard_items i
              on i.dashboard_id = d.id and i.tenant_id = d.tenant_id
            where d.tenant_id = :tenant_id and d.user_id = :user_id
            group by d.id
            order by d.created_at, d.id
            """
        ),
        {"tenant_id": tenant_id, "user_id": user_id},
    ).mappings().all()
    return [
        DashboardSummary(
            id=row["id"],
            name=row["name"],
            updated_at=row["updated_at"],
            chart_count=row["chart_count"],
        )
        for row in rows
    ]


def dashboard_name_taken(
    session: Session,
    tenant_id: UUID,
    user_id: UUID,
    name: str,
    *,
    exclude_id: UUID | None = None,
) -> bool:
    """Whether this User already has a Dashboard with this name, ignoring case."""
    sql = (
        "select 1 from dashboards "
        "where tenant_id = :tenant_id and user_id = :user_id "
        "and lower(name) = lower(:name)"
    )
    params: dict[str, object] = {
        "tenant_id": tenant_id,
        "user_id": user_id,
        "name": name,
    }
    if exclude_id is not None:
        sql += " and id <> :exclude_id"
        params["exclude_id"] = exclude_id
    return (
        session.execute(text(sql + " limit 1"), params).scalar_one_or_none()
        is not None
    )


def create_dashboard(
    session: Session,
    tenant_id: UUID,
    *,
    user_id: UUID,
    name: str,
) -> UUID | None:
    """Insert one Dashboard, or None when this User already used the name."""
    return session.execute(
        text(
            """
            insert into dashboards (tenant_id, user_id, name)
            values (:tenant_id, :user_id, :name)
            on conflict (user_id, lower(name)) do nothing
            returning id
            """
        ),
        {"tenant_id": tenant_id, "user_id": user_id, "name": name},
    ).scalar_one_or_none()


def get_dashboard(
    session: Session, tenant_id: UUID, dashboard_id: UUID, user_id: UUID
) -> DashboardDetail | None:
    """One of the caller's Dashboards with its items, or None."""
    header = session.execute(
        text(
            """
            select id, name, updated_at
            from dashboards
            where tenant_id = :tenant_id
              and user_id = :user_id
              and id = :dashboard_id
            """
        ),
        {
            "tenant_id": tenant_id,
            "user_id": user_id,
            "dashboard_id": dashboard_id,
        },
    ).mappings().one_or_none()
    if header is None:
        return None
    rows = session.execute(
        text(
            """
            select i.id, i.chart_id, c.name as chart_name,
                   c.chart_config->>'type' as chart_type,
                   ds.name as dataset_name, i.width, i.position,
                   ds.period_days
            from dashboard_items i
            join charts c
              on c.id = i.chart_id and c.tenant_id = i.tenant_id
            join datasets ds
              on ds.id = c.dataset_id and ds.tenant_id = c.tenant_id
            where i.tenant_id = :tenant_id and i.dashboard_id = :dashboard_id
            order by i.position, i.created_at, i.id
            """
        ),
        {"tenant_id": tenant_id, "dashboard_id": dashboard_id},
    ).mappings().all()
    return DashboardDetail(
        id=header["id"],
        name=header["name"],
        updated_at=header["updated_at"],
        items=tuple(
            DashboardItem(
                id=row["id"],
                chart_id=row["chart_id"],
                chart_name=row["chart_name"],
                chart_type=row["chart_type"],
                dataset_name=row["dataset_name"],
                width=row["width"],
                position=row["position"],
                period_days=row["period_days"],
            )
            for row in rows
        ),
    )


def _touch_dashboard(
    session: Session, tenant_id: UUID, dashboard_id: UUID, user_id: UUID
) -> None:
    session.execute(
        text(
            """
            update dashboards set updated_at = now()
            where tenant_id = :tenant_id
              and user_id = :user_id
              and id = :dashboard_id
            """
        ),
        {
            "tenant_id": tenant_id,
            "user_id": user_id,
            "dashboard_id": dashboard_id,
        },
    )


def rename_dashboard(
    session: Session,
    tenant_id: UUID,
    dashboard_id: UUID,
    user_id: UUID,
    name: str,
) -> bool:
    """Rename one of the caller's Dashboards. False means no matching row."""
    result = session.execute(
        text(
            """
            update dashboards
            set name = :name, updated_at = now()
            where tenant_id = :tenant_id
              and user_id = :user_id
              and id = :dashboard_id
            """
        ),
        {
            "tenant_id": tenant_id,
            "user_id": user_id,
            "dashboard_id": dashboard_id,
            "name": name,
        },
    )
    return result.rowcount == 1


def delete_dashboard(
    session: Session, tenant_id: UUID, dashboard_id: UUID, user_id: UUID
) -> bool:
    """Delete one Dashboard and its items; the Charts themselves remain."""
    result = session.execute(
        text(
            """
            delete from dashboards
            where tenant_id = :tenant_id
              and user_id = :user_id
              and id = :dashboard_id
            """
        ),
        {
            "tenant_id": tenant_id,
            "user_id": user_id,
            "dashboard_id": dashboard_id,
        },
    )
    return result.rowcount == 1


def add_dashboard_item(
    session: Session,
    tenant_id: UUID,
    dashboard_id: UUID,
    user_id: UUID,
    chart_id: UUID,
) -> UUID | None:
    """Append a Chart with its default width; None means it was already there."""
    item_id = session.execute(
        text(
            """
            insert into dashboard_items
                (tenant_id, dashboard_id, chart_id, position, width)
            select :tenant_id, :dashboard_id, c.id,
                   coalesce(max(i.position) + 1, 0), """
            + _DEFAULT_WIDTH
            + """
            from charts c
            left join dashboard_items i
              on i.dashboard_id = :dashboard_id and i.tenant_id = c.tenant_id
            where c.tenant_id = :tenant_id
              and c.user_id = :user_id
              and c.id = :chart_id
            group by c.id
            on conflict (dashboard_id, chart_id) do nothing
            returning id
            """
        ),
        {
            "tenant_id": tenant_id,
            "dashboard_id": dashboard_id,
            "user_id": user_id,
            "chart_id": chart_id,
        },
    ).scalar_one_or_none()
    if item_id is not None:
        _touch_dashboard(session, tenant_id, dashboard_id, user_id)
    return item_id


def move_dashboard_item(
    session: Session,
    tenant_id: UUID,
    dashboard_id: UUID,
    user_id: UUID,
    item_id: UUID,
    position: int,
) -> bool:
    """Move an item to a clamped index, keeping positions contiguous."""
    current = session.execute(
        text(
            """
            select i.position, count(*) over () as total
            from dashboard_items i
            join dashboards d
              on d.id = i.dashboard_id and d.tenant_id = i.tenant_id
            where i.tenant_id = :tenant_id and i.dashboard_id = :dashboard_id
              and i.id = :item_id and d.user_id = :user_id
            """
        ),
        {
            "tenant_id": tenant_id,
            "dashboard_id": dashboard_id,
            "item_id": item_id,
            "user_id": user_id,
        },
    ).mappings().one_or_none()
    if current is None:
        return False
    target = max(0, min(position, current["total"] - 1))
    old = current["position"]
    if target != old:
        if target > old:
            session.execute(
                text(
                    """
                    update dashboard_items set position = position - 1
                    where tenant_id = :tenant_id and dashboard_id = :dashboard_id
                      and position > :old and position <= :target
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "dashboard_id": dashboard_id,
                    "old": old,
                    "target": target,
                },
            )
        else:
            session.execute(
                text(
                    """
                    update dashboard_items set position = position + 1
                    where tenant_id = :tenant_id and dashboard_id = :dashboard_id
                      and position >= :target and position < :old
                    """
                ),
                {
                    "tenant_id": tenant_id,
                    "dashboard_id": dashboard_id,
                    "old": old,
                    "target": target,
                },
            )
        session.execute(
            text(
                "update dashboard_items set position = :target "
                "where tenant_id = :tenant_id and dashboard_id = :dashboard_id "
                "and id = :item_id"
            ),
            {
                "tenant_id": tenant_id,
                "dashboard_id": dashboard_id,
                "item_id": item_id,
                "target": target,
            },
        )
    _touch_dashboard(session, tenant_id, dashboard_id, user_id)
    return True


def resize_dashboard_item(
    session: Session,
    tenant_id: UUID,
    dashboard_id: UUID,
    user_id: UUID,
    item_id: UUID,
    width: str,
) -> bool:
    """Set an item's width; False when the caller does not own it."""
    result = session.execute(
        text(
            """
            update dashboard_items i set width = :width
            from dashboards d
            where i.dashboard_id = d.id and d.tenant_id = i.tenant_id
              and i.tenant_id = :tenant_id and i.dashboard_id = :dashboard_id
              and i.id = :item_id and d.user_id = :user_id
            """
        ),
        {
            "tenant_id": tenant_id,
            "dashboard_id": dashboard_id,
            "item_id": item_id,
            "user_id": user_id,
            "width": width,
        },
    )
    if result.rowcount != 1:
        return False
    _touch_dashboard(session, tenant_id, dashboard_id, user_id)
    return True


def remove_dashboard_item(
    session: Session,
    tenant_id: UUID,
    dashboard_id: UUID,
    user_id: UUID,
    item_id: UUID,
) -> bool:
    """Remove one item from a Dashboard, close the gap, and keep its Chart."""
    result = session.execute(
        text(
            """
            delete from dashboard_items i
            using dashboards d
            where i.dashboard_id = d.id and d.tenant_id = i.tenant_id
              and i.tenant_id = :tenant_id and i.dashboard_id = :dashboard_id
              and i.id = :item_id and d.user_id = :user_id
            returning i.position
            """
        ),
        {
            "tenant_id": tenant_id,
            "dashboard_id": dashboard_id,
            "item_id": item_id,
            "user_id": user_id,
        },
    ).scalar_one_or_none()
    if result is None:
        return False
    session.execute(
        text(
            """
            update dashboard_items set position = position - 1
            where tenant_id = :tenant_id and dashboard_id = :dashboard_id
              and position > :removed
            """
        ),
        {
            "tenant_id": tenant_id,
            "dashboard_id": dashboard_id,
            "removed": result,
        },
    )
    _touch_dashboard(session, tenant_id, dashboard_id, user_id)
    return True


