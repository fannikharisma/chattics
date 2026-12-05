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

#Start of Task 03-01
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
#End of Task 03-01

#Start of Task 05-03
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
#End of Task 05-03

#Start of Task 06-03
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
#End of Task 06-03

#Start of Task 07-05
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
            "select kpi_id, label from kpi_inputs "
            "where tenant_id = :tenant_id order by created_at"
        ),
        {"tenant_id": tenant_id},
    ).mappings():
        inputs.setdefault(row["kpi_id"], []).append(row["label"])
    rules: dict[UUID, list[str]] = {}
    for row in session.execute(
        text(
            "select kpi_id, rule from kpi_rules "
            "where tenant_id = :tenant_id order by created_at"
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
) -> UUID:
    """One message row. The caller commits."""
    return session.execute(
        text(
            """
            insert into messages (tenant_id, conversation_id, role, kind, content)
            values (:tenant_id, :conversation_id, :role, :kind,
                    cast(:content as jsonb))
            returning id
            """
        ),
        {
            "tenant_id": tenant_id,
            "conversation_id": conversation_id,
            "role": role,
            "kind": kind,
            "content": json.dumps(content),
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
) -> None:
    """The permanent record of one ask. The caller commits."""
    session.execute(
        text(
            """
            insert into query_log
                (tenant_id, user_id, conversation_id, question, query_text,
                 query_template, period_days, kpi_id, assumption_text, verdict,
                 result, row_count, duration_ms, trimmed, retry_note, checks)
            values
                (:tenant_id, :user_id, :conversation_id, :question, :query_text,
                 :query_template, :period_days, :kpi_id, :assumption_text,
                 :verdict, :result, :row_count, :duration_ms, :trimmed,
                 :retry_note, cast(:checks as jsonb))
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
        },
    )
#End of Task 07-05