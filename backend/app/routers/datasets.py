"""Datasets: save, list, open live, rename and delete a User's saved tables.

Every lookup is Tenant-scoped and owner-scoped inside ``repo``. A Dataset that
is not the caller's is a 404. The Query template never leaves the backend.
"""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import get_tenant_context, require_user
from app.connectors import ConnectorFactory, get_connector_factory
from app.db import get_session
from app.errors import AppError
from app.repo import (
    DatasetDetail,
    DatasetSummary,
    TenantRecord,
    UserRecord,
    create_dataset,
    dataset_name_taken,
    delete_dataset,
    get_dataset_detail,
    get_message,
    get_saveable_result,
    list_datasets,
    rename_dataset,
)
from app.rerun import rerun_template

router = APIRouter(prefix="/api/datasets", tags=["datasets"])

_NOT_FOUND = "This Dataset could not be found."
_MESSAGE_NOT_FOUND = "This message was not found."
_NO_RESULT = "There is no saved result to save as a Dataset."
_NAME_REQUIRED = "Enter a name for this Dataset."
_NAME_TAKEN = "You already have a Dataset with this name. Choose another name."


class DatasetCreateRequest(BaseModel):
    message_id: UUID
    name: str = ""


class DatasetRenameRequest(BaseModel):
    name: str = ""


class DatasetResponse(BaseModel):
    id: UUID
    name: str
    question: str
    period_days: int
    saved_at: datetime


class DatasetSummaryResponse(BaseModel):
    id: UUID
    name: str
    question: str
    period_days: int
    saved_at: datetime
    used_in: int
    charts: list[str]


class DatasetChartResponse(BaseModel):
    id: UUID
    name: str
    dashboards: list[str]


class DatasetDetailResponse(BaseModel):
    id: UUID
    name: str
    question: str
    period_days: int
    saved_at: datetime
    used_in: int
    charts: list[DatasetChartResponse]
    columns: list[str]
    rows: list[list[Any]]
    row_count: int


def _today() -> date:
    return date.today()


def _summary(record: DatasetDetail) -> DatasetSummaryResponse:
    return DatasetSummaryResponse(
        id=record.id,
        name=record.name,
        question=record.question,
        period_days=record.period_days,
        saved_at=record.created_at,
        used_in=len(record.charts),
        charts=[chart.name for chart in record.charts],
    )


def _in_use(record: DatasetDetail) -> AppError:
    charts = [
        (
            f"{chart.name} (on {', '.join(chart.dashboards)})"
            if chart.dashboards
            else f"{chart.name} (not on a Dashboard)"
        )
        for chart in record.charts
    ]
    dashboards = sorted(
        {name for chart in record.charts for name in chart.dashboards}
    )
    message = (
        f"This Dataset is used by {len(charts)} "
        f"{'Chart' if len(charts) == 1 else 'Charts'}: "
        f"{'; '.join(charts)}. Delete or change those Charts first."
    )
    return AppError(
        "dataset_in_use",
        message,
        409,
        {
            "charts": ", ".join(chart.name for chart in record.charts),
            "dashboards": ", ".join(dashboards),
        },
    )


@router.post("", response_model=DatasetResponse, status_code=201)
def save_dataset(
    body: DatasetCreateRequest,
    identity: UserRecord = Depends(require_user),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> DatasetResponse:
    """Save one of the caller's results with its template and Period."""
    name = body.name.strip()
    if not name:
        raise AppError(
            "dataset_name_required",
            _NAME_REQUIRED,
            400,
            {"name": _NAME_REQUIRED},
        )

    message = get_message(session, tenant.id, body.message_id, identity.id)
    if message is None:
        raise AppError("not_found", _MESSAGE_NOT_FOUND, 404)

    source = get_saveable_result(
        session, tenant.id, body.message_id, identity.id
    )
    if source is None:
        raise AppError("no_result_to_save", _NO_RESULT, 409)

    created = create_dataset(
        session,
        tenant.id,
        user_id=identity.id,
        name=name,
        question=source.question,
        query_template=source.query_template,
        period_days=source.period_days,
        query_text=source.query_text,
        source_message_id=body.message_id,
    )
    if created is None:
        raise AppError("dataset_name_taken", _NAME_TAKEN, 409)
    session.commit()

    return DatasetResponse(
        id=created.id,
        name=created.name,
        question=created.question,
        period_days=created.period_days,
        saved_at=created.created_at,
    )


@router.get("", response_model=list[DatasetSummaryResponse])
def read_datasets(
    search: str | None = Query(default=None),
    identity: UserRecord = Depends(require_user),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> list[DatasetSummaryResponse]:
    """The caller's Datasets, newest first; search matches name or Question."""
    return [
        DatasetSummaryResponse(
            id=record.id,
            name=record.name,
            question=record.question,
            period_days=record.period_days,
            saved_at=record.created_at,
            used_in=record.used_in,
            charts=list(record.chart_names),
        )
        for record in list_datasets(session, tenant.id, identity.id, search)
    ]


@router.get("/{dataset_id}", response_model=DatasetDetailResponse)
def read_dataset(
    dataset_id: UUID,
    identity: UserRecord = Depends(require_user),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
    connector_factory: ConnectorFactory = Depends(get_connector_factory),
) -> DatasetDetailResponse:
    """One Dataset re-run live with today's dates. Never calls the AI."""
    record = get_dataset_detail(
        session, tenant.id, dataset_id, identity.id
    )
    if record is None:
        raise AppError("not_found", _NOT_FOUND, 404)

    live = rerun_template(
        session,
        tenant,
        record.query_template,
        record.period_days,
        connector_factory=connector_factory,
        today=_today(),
    )
    return DatasetDetailResponse(
        id=record.id,
        name=record.name,
        question=record.question,
        period_days=record.period_days,
        saved_at=record.created_at,
        used_in=len(record.charts),
        charts=[
            DatasetChartResponse(
                id=chart.id,
                name=chart.name,
                dashboards=list(chart.dashboards),
            )
            for chart in record.charts
        ],
        columns=live.columns,
        rows=live.rows,
        row_count=len(live.rows),
    )


@router.patch("/{dataset_id}", response_model=DatasetSummaryResponse)
def rename_one_dataset(
    dataset_id: UUID,
    body: DatasetRenameRequest,
    identity: UserRecord = Depends(require_user),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> DatasetSummaryResponse:
    """Rename one of the caller's Datasets; names stay unique per User."""
    name = body.name.strip()
    if not name:
        raise AppError(
            "dataset_name_required",
            _NAME_REQUIRED,
            400,
            {"name": _NAME_REQUIRED},
        )
    record = get_dataset_detail(
        session, tenant.id, dataset_id, identity.id
    )
    if record is None:
        raise AppError("not_found", _NOT_FOUND, 404)
    if dataset_name_taken(
        session,
        tenant.id,
        identity.id,
        name,
        exclude_id=dataset_id,
    ):
        raise AppError(
            "dataset_name_taken", _NAME_TAKEN, 409, {"name": _NAME_TAKEN}
        )

    try:
        if not rename_dataset(
            session, tenant.id, dataset_id, identity.id, name
        ):
            raise AppError("not_found", _NOT_FOUND, 404)
        session.commit()
    except IntegrityError:
        session.rollback()
        raise AppError(
            "dataset_name_taken", _NAME_TAKEN, 409, {"name": _NAME_TAKEN}
        ) from None

    updated = get_dataset_detail(
        session, tenant.id, dataset_id, identity.id
    )
    if updated is None:  # cannot happen after a successful update
        raise AppError("not_found", _NOT_FOUND, 404)
    return _summary(updated)


@router.delete("/{dataset_id}", status_code=204)
def delete_one_dataset(
    dataset_id: UUID,
    identity: UserRecord = Depends(require_user),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> None:
    """Delete an unused Dataset; name the Charts and Dashboards that block it."""
    record = get_dataset_detail(
        session, tenant.id, dataset_id, identity.id
    )
    if record is None:
        raise AppError("not_found", _NOT_FOUND, 404)
    if record.charts:
        raise _in_use(record)

    try:
        if not delete_dataset(
            session, tenant.id, dataset_id, identity.id
        ):
            raise AppError("not_found", _NOT_FOUND, 404)
        session.commit()
    except IntegrityError:
        session.rollback()
        blocked = get_dataset_detail(
            session, tenant.id, dataset_id, identity.id
        )
        if blocked is not None and blocked.charts:
            raise _in_use(blocked) from None
        raise AppError(
            "dataset_in_use",
            "This Dataset is used by a Chart. Delete or change that Chart first.",
            409,
        ) from None
