"""KPIs: the Tenant Admin's definitions, read, validated, saved and removed.

Every rule lives in ``app.kpis`` and every query in ``app.repo``; this module
only turns HTTP into those calls. The reading text comes from one function in
``app.briefing``, the same one the briefing uses.
"""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import get_tenant_context, require_tenant_admin
from app.briefing import KpiBrief, kpi_ai_reading
from app.db import get_session
from app.errors import AppError
from app.kpis import (
    KpiDefinition,
    KpiInput,
    cleaned,
    input_text,
    validate_definition,
)
from app.repo import (
    KpiDetailRecord,
    TenantRecord,
    UserRecord,
    create_kpi,
    delete_kpi,
    get_kpi_detail,
    get_kpi_sources,
    get_tenant_settings,
    kpi_dependents,
    kpi_name_taken,
    kpi_reaches,
    list_kpis,
    replace_kpi,
)

router = APIRouter(prefix="/api/semantic", tags=["kpis"])


class KpiInputPayload(BaseModel):
    source_type: Literal["column", "kpi"]
    source_ref: UUID
    label: str = ""


class KpiWriteRequest(BaseModel):
    name: str = ""
    also_called: str | None = None
    description: str | None = None
    grain: str = ""
    time_column: str = ""
    formula: str = ""
    default_period_days: int | None = None
    unit: str | None = None
    inputs: list[KpiInputPayload] = Field(default_factory=list)
    rules: list[str] = Field(default_factory=list)


class KpiInputResponse(BaseModel):
    id: UUID
    source_type: Literal["column", "kpi"]
    source_ref: UUID
    label: str
    source_name: str


class KpiSummaryResponse(BaseModel):
    id: UUID
    name: str
    also_called: str | None
    grain: str
    default_period_days: int | None
    input_count: int
    ai_reading: str


class KpiDetailResponse(KpiSummaryResponse):
    description: str | None
    time_column: str
    formula: str
    unit: str | None
    inputs: list[KpiInputResponse]
    rules: list[str]


class KpiReadingResponse(BaseModel):
    text: str


def _not_found() -> AppError:
    return AppError("not_found", "This KPI could not be found.", 404)


def _duplicate() -> AppError:
    return AppError(
        "duplicate_kpi_name",
        "Another KPI already uses this name.",
        409,
        {"name": "Another KPI already uses this name."},
    )


def _definition(payload: KpiWriteRequest) -> KpiDefinition:
    return cleaned(
        KpiDefinition(
            name=payload.name,
            grain=payload.grain,
            time_column=payload.time_column,
            formula=payload.formula,
            default_period_days=payload.default_period_days,
            also_called=payload.also_called,
            description=payload.description,
            unit=payload.unit,
            inputs=tuple(
                KpiInput(item.source_type, item.source_ref, item.label)
                for item in payload.inputs
            ),
            rules=tuple(payload.rules),
        )
    )


def _validate(
    session: Session,
    tenant: TenantRecord,
    definition: KpiDefinition,
    kpi_id: UUID | None,
) -> int:
    """Gather the database facts once, then apply every pure rule."""
    maximum = get_tenant_settings(session, tenant.id).maximum_period_days
    column_ids = [
        item.source_ref
        for item in definition.inputs
        if item.source_type == "column"
    ]
    kpi_ids = [
        item.source_ref
        for item in definition.inputs
        if item.source_type == "kpi"
    ]
    sources = get_kpi_sources(session, tenant.id, column_ids, kpi_ids)
    validate_definition(
        definition,
        maximum_period_days=maximum,
        duplicate_name=kpi_name_taken(
            session, tenant.id, definition.name, exclude_id=kpi_id
        ),
        sources=sources,
        kpi_id=kpi_id,
        would_cycle=(
            kpi_id is not None
            and kpi_reaches(
                session,
                tenant.id,
                kpi_id=kpi_id,
                start_ids=kpi_ids,
            )
        ),
    )
    return maximum


def _brief(record: KpiDetailRecord) -> KpiBrief:
    return KpiBrief(
        name=record.name,
        grain=record.grain,
        time_column=record.time_column,
        formula=record.formula,
        also_called=record.also_called,
        description=record.description,
        unit=record.unit,
        default_period_days=record.default_period_days,
        inputs=tuple(
            input_text(item.label, item.source_name) for item in record.inputs
        ),
        rules=record.rules,
        id=record.id,
    )


def _detail_response(
    record: KpiDetailRecord, maximum_period_days: int
) -> KpiDetailResponse:
    return KpiDetailResponse(
        id=record.id,
        name=record.name,
        also_called=record.also_called,
        grain=record.grain,
        default_period_days=record.default_period_days,
        input_count=len(record.inputs),
        ai_reading=kpi_ai_reading(_brief(record), maximum_period_days),
        description=record.description,
        time_column=record.time_column,
        formula=record.formula,
        unit=record.unit,
        inputs=[
            KpiInputResponse(
                id=item.id,
                source_type=item.source_type,
                source_ref=item.source_ref,
                label=item.label,
                source_name=item.source_name,
            )
            for item in record.inputs
        ],
        rules=list(record.rules),
    )


@router.get("/kpis", response_model=list[KpiSummaryResponse])
def read_kpis(
    _identity: UserRecord = Depends(require_tenant_admin),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> list[KpiSummaryResponse]:
    """Every KPI of the Tenant, with the same reading the detail gives."""
    maximum = get_tenant_settings(session, tenant.id).maximum_period_days
    return [
        KpiSummaryResponse(
            id=kpi.id,
            name=kpi.name,
            also_called=kpi.also_called,
            grain=kpi.grain,
            default_period_days=kpi.default_period_days,
            input_count=len(kpi.inputs),
            ai_reading=kpi_ai_reading(kpi, maximum),
        )
        for kpi in list_kpis(session, tenant.id)
    ]


@router.get("/kpis/{kpi_id}", response_model=KpiDetailResponse)
def read_kpi(
    kpi_id: UUID,
    _identity: UserRecord = Depends(require_tenant_admin),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> KpiDetailResponse:
    record = get_kpi_detail(session, tenant.id, kpi_id)
    if record is None:
        raise _not_found()
    maximum = get_tenant_settings(session, tenant.id).maximum_period_days
    return _detail_response(record, maximum)


@router.post("/kpis", response_model=KpiDetailResponse, status_code=201)
def create_kpi_definition(
    payload: KpiWriteRequest,
    _identity: UserRecord = Depends(require_tenant_admin),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> KpiDetailResponse:
    definition = _definition(payload)
    maximum = _validate(session, tenant, definition, None)
    try:
        kpi_id = create_kpi(session, tenant.id, definition)
        session.commit()
    except IntegrityError:
        session.rollback()
        raise _duplicate() from None
    record = get_kpi_detail(session, tenant.id, kpi_id)
    if record is None:  # cannot happen after a successful insert
        raise _not_found()
    return _detail_response(record, maximum)


@router.put("/kpis/{kpi_id}", response_model=KpiDetailResponse)
def update_kpi_definition(
    kpi_id: UUID,
    payload: KpiWriteRequest,
    _identity: UserRecord = Depends(require_tenant_admin),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> KpiDetailResponse:
    if get_kpi_detail(session, tenant.id, kpi_id) is None:
        raise _not_found()
    definition = _definition(payload)
    maximum = _validate(session, tenant, definition, kpi_id)
    try:
        if not replace_kpi(session, tenant.id, kpi_id, definition):
            session.rollback()
            raise _not_found()
        session.commit()
    except IntegrityError:
        session.rollback()
        raise _duplicate() from None
    record = get_kpi_detail(session, tenant.id, kpi_id)
    if record is None:  # cannot happen after a successful update
        raise _not_found()
    return _detail_response(record, maximum)


@router.delete("/kpis/{kpi_id}", status_code=204)
def delete_kpi_definition(
    kpi_id: UUID,
    _identity: UserRecord = Depends(require_tenant_admin),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> None:
    dependents = kpi_dependents(session, tenant.id, kpi_id)
    if dependents:
        names = ", ".join(dependents)
        raise AppError(
            "kpi_in_use",
            f"Other KPIs use this one: {names}. Delete or change them first.",
            409,
            {"kpis": names},
        )
    if not delete_kpi(session, tenant.id, kpi_id):
        raise _not_found()
    session.commit()


@router.get("/kpis/{kpi_id}/reading", response_model=KpiReadingResponse)
def read_kpi_reading(
    kpi_id: UUID,
    _identity: UserRecord = Depends(require_tenant_admin),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> KpiReadingResponse:
    record = get_kpi_detail(session, tenant.id, kpi_id)
    if record is None:
        raise _not_found()
    maximum = get_tenant_settings(session, tenant.id).maximum_period_days
    return KpiReadingResponse(text=kpi_ai_reading(_brief(record), maximum))