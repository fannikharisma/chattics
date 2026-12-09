"""Query Log reads: the Tenant Admin's permanent audit trail.

Only two GET endpoints exist. The pipeline writes every row; this module never
writes, edits or deletes. The Query text appears only in the single-entry
detail, so a list response can never leak it.
"""

from datetime import datetime
from typing import Literal, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth import get_tenant_context, require_tenant_admin
from app.db import get_session
from app.errors import AppError
from app.periods import trim_note
from app.repo import (
    QueryLogAsker,
    QueryLogDetail,
    QueryLogListItem,
    TenantRecord,
    UserRecord,
    get_query_log_entry,
    list_query_log,
)

router = APIRouter(prefix="/api/query-log", tags=["query-log"])

VerdictValue = Literal["confirmed", "rejected", "no_answer", "kpi_matched"]
ResultValue = Literal["succeeded", "succeeded_after_retry", "failed"]
Role = Literal["platform_admin", "tenant_admin", "user"]
VerdictFilter = Literal["all", "confirmed", "rejected", "no_answer", "kpi_matched"]
ResultFilter = Literal["all", "succeeded", "succeeded_after_retry", "failed"]

_DEFAULT_LIMIT = 50
_MAX_LIMIT = 200
_NOT_FOUND = "This Query Log entry could not be found."
_CHECK_LABELS = (
    ("read_only", "Read-only"),
    ("allowed_tables", "Allowed tables only"),
    ("maximum_period", "Within the Maximum Period"),
    ("row_limit", "Row limit applied"),
)


class AskerResponse(BaseModel):
    id: UUID
    name: str
    role: Role
    display_name: str


class QueryLogAskerDetail(AskerResponse):
    email: str


class QueryLogRowResponse(BaseModel):
    id: UUID
    created_at: datetime
    asked_by: AskerResponse
    question: str
    verdict: VerdictValue
    result: ResultValue


class QueryLogListResponse(BaseModel):
    items: list[QueryLogRowResponse]
    total: int
    limit: int
    offset: int
    askers: list[AskerResponse]


class CheckResponse(BaseModel):
    key: str
    label: str
    text: str


class QueryLogDetailResponse(BaseModel):
    id: UUID
    created_at: datetime
    question: str
    asked_by: QueryLogAskerDetail
    verdict: VerdictValue
    result: ResultValue
    row_count: int | None
    duration_ms: int | None
    error: str | None
    kpi_name: str | None
    assumption_text: str | None
    trimmed: bool
    trim_note: str | None
    retry_note: str | None
    query_text: str | None
    checks: list[CheckResponse]


def _display_name(name: str, role: str) -> str:
    return f"{name} (Platform Admin)" if role == "platform_admin" else name


def _asker(record: QueryLogAsker) -> AskerResponse:
    return AskerResponse(
        id=record.id,
        name=record.name,
        role=cast(Role, record.role),
        display_name=_display_name(record.name, record.role),
    )


def _list_item(record: QueryLogListItem) -> QueryLogRowResponse:
    return QueryLogRowResponse(
        id=record.id,
        created_at=record.created_at,
        asked_by=AskerResponse(
            id=record.asked_by_id,
            name=record.asked_by_name,
            role=cast(Role, record.asked_by_role),
            display_name=_display_name(
                record.asked_by_name, record.asked_by_role
            ),
        ),
        question=record.question,
        verdict=cast(VerdictValue, record.verdict),
        result=cast(ResultValue, record.result),
    )


def _detail(entry: QueryLogDetail) -> QueryLogDetailResponse:
    checks = [
        CheckResponse(key=key, label=label, text=entry.checks[key])
        for key, label in _CHECK_LABELS
        if key in (entry.checks or {})
    ]
    return QueryLogDetailResponse(
        id=entry.id,
        created_at=entry.created_at,
        question=entry.question,
        asked_by=QueryLogAskerDetail(
            id=entry.asker_id,
            name=entry.asker_name,
            role=cast(Role, entry.asker_role),
            display_name=_display_name(entry.asker_name, entry.asker_role),
            email=entry.asker_email,
        ),
        verdict=cast(VerdictValue, entry.verdict),
        result=cast(ResultValue, entry.result),
        row_count=entry.row_count,
        duration_ms=entry.duration_ms,
        error=entry.error_message,
        kpi_name=entry.kpi_name,
        assumption_text=entry.assumption_text,
        trimmed=entry.trimmed,
        trim_note=(
            trim_note(entry.period_days)
            if entry.trimmed and entry.period_days is not None
            else None
        ),
        retry_note=entry.retry_note,
        query_text=entry.query_text,
        checks=checks,
    )


@router.get("", response_model=QueryLogListResponse)
def read_query_log(
    search: str | None = Query(default=None),
    user_id: UUID | None = Query(default=None),
    verdict: VerdictFilter = Query(default="all"),
    result: ResultFilter = Query(default="all"),
    limit: int = Query(default=_DEFAULT_LIMIT, ge=1),
    offset: int = Query(default=0, ge=0),
    _identity: UserRecord = Depends(require_tenant_admin),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> QueryLogListResponse:
    page_limit = min(limit, _MAX_LIMIT)
    page = list_query_log(
        session,
        tenant.id,
        search=search,
        user_id=user_id,
        verdict=verdict,
        result=result,
        limit=page_limit,
        offset=offset,
    )
    return QueryLogListResponse(
        items=[_list_item(item) for item in page.items],
        total=page.total,
        limit=page_limit,
        offset=offset,
        askers=[_asker(asker) for asker in page.askers],
    )


@router.get("/{entry_id}", response_model=QueryLogDetailResponse)
def read_query_log_entry(
    entry_id: UUID,
    _identity: UserRecord = Depends(require_tenant_admin),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> QueryLogDetailResponse:
    entry = get_query_log_entry(session, tenant.id, entry_id)
    if entry is None:
        raise AppError("not_found", _NOT_FOUND, 404)
    return _detail(entry)