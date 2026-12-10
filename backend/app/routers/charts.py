"""Charts: a private Chart on one of the caller's saved Datasets.

Every lookup is Tenant-scoped and owner-scoped inside ``repo``. A Chart that is
not the caller's is a 404. Opening a Chart re-runs the Dataset's stored Query;
the AI is only asked for a type suggestion, never for data.
"""

import re
from datetime import date
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, model_serializer
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai import AI, ChartSuggestion, ModelTarget, get_ai
from app.auth import get_tenant_context, require_user
from app.connectors import ConnectorFactory, get_connector_factory
from app.crypto import decrypt
from app.db import get_session
from app.errors import AppError
from app.repo import (
    ChartDetail,
    ChartSummary,
    DatasetDetail,
    TenantRecord,
    UserRecord,
    chart_name_taken,
    create_chart,
    delete_chart,
    get_chart,
    get_dataset_detail,
    get_model_settings,
    list_charts,
    update_chart,
)
from app.rerun import rerun_template

router = APIRouter(prefix="/api/charts", tags=["charts"])

_NOT_FOUND = "This Chart could not be found."
_DATASET_NOT_FOUND = "This Dataset could not be found."
_NAME_REQUIRED = "Enter a title for this Chart."
_NAME_TAKEN = "You already have a Chart with this title. Choose another title."
_TYPES = ("bar", "line", "pie", "single_number")
_DATE_LIKE = re.compile(
    r"(date|time|month|day|year)", re.IGNORECASE
)


class ChartCreateRequest(BaseModel):
    dataset_id: UUID
    name: str = ""
    config: dict[str, Any] = Field(default_factory=dict)


class ChartUpdateRequest(BaseModel):
    name: str | None = None
    dataset_id: UUID | None = None
    config: dict[str, Any] | None = None


class ChartSuggestionRequest(BaseModel):
    dataset_id: UUID


class ChartConfigPayload(BaseModel):
    type: Literal["bar", "line", "pie", "single_number"]
    x: str | None = None
    y: str | None = None
    slices: str | None = None
    slice_size: str | None = None
    number_mode: Literal["first", "total"] | None = None

    @model_serializer
    def _without_empty_fields(self) -> dict[str, str]:
        return {
            key: value
            for key, value in self.__dict__.items()
            if value is not None
        }


class ChartSummaryResponse(BaseModel):
    id: UUID
    name: str
    dataset_id: UUID
    dataset_name: str
    type: str
    dashboards: list[str]


class ChartResponse(ChartSummaryResponse):
    config: ChartConfigPayload


class ChartDataResponse(BaseModel):
    columns: list[str]
    rows: list[list[Any]]
    dataset_name: str
    period_days: int
    config: ChartConfigPayload


class ChartSuggestionResponse(BaseModel):
    type: str
    reason: str
    config: ChartConfigPayload


class ChartDeleteResponse(BaseModel):
    removed_from: list[str]


def _today() -> date:
    return date.today()


def _invalid(message: str) -> AppError:
    return AppError(
        "invalid_chart_config", message, 400, {"config": message}
    )


def _column(raw: dict[str, Any], key: str, label: str, columns: list[str]) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not value.strip():
        raise _invalid(f"Choose a column for {label}.")
    value = value.strip()
    if value not in columns:
        raise _invalid(f"The column “{value}” is not in this Dataset.")
    return value


def _normalise_config(
    raw: dict[str, Any], columns: list[str]
) -> dict[str, Any]:
    """Keep only the fields the chosen type uses, after checking its columns."""
    kind = raw.get("type")
    if kind not in _TYPES:
        raise _invalid("Choose Bar, Line, Pie or Single number.")

    if kind in ("bar", "line"):
        return {
            "type": kind,
            "x": _column(raw, "x", "Horizontal", columns),
            "y": _column(raw, "y", "Vertical", columns),
        }
    if kind == "pie":
        return {
            "type": kind,
            "slices": _column(raw, "slices", "Slices", columns),
            "slice_size": _column(raw, "slice_size", "Slice size", columns),
        }

    mode = raw.get("number_mode")
    if mode not in ("first", "total"):
        raise _invalid("Choose whether to show the first row or the total.")
    config: dict[str, Any] = {"type": kind, "number_mode": mode}
    if raw.get("y"):
        config["y"] = _column(raw, "y", "Number to show", columns)
    return config


def _fallback(columns: list[str]) -> ChartSuggestion:
    """A deterministic suggestion when the AI is unavailable."""
    if len(columns) <= 1:
        return ChartSuggestion(type="single_number", number_mode="first")
    date_column = next(
        (column for column in columns if _DATE_LIKE.search(column)), None
    )
    numbers = [
        column for column in columns if not _DATE_LIKE.search(column)
    ]
    if date_column is not None:
        return ChartSuggestion(
            type="line",
            x=date_column,
            y=numbers[0] if numbers else date_column,
        )
    return ChartSuggestion(
        type="bar", x=columns[0], y=numbers[-1] if numbers else columns[-1]
    )


def _target(session: Session, tenant_id: UUID) -> ModelTarget | None:
    model = get_model_settings(session, tenant_id)
    if (
        model is None
        or model.status != "working"
        or not model.provider
        or not model.model_name
        or not model.api_key_encrypted
    ):
        return None
    return ModelTarget(
        provider=model.provider,
        model_name=model.model_name,
        address=model.address or "",
        api_key=decrypt(model.api_key_encrypted),
    )


def _suggest(
    session: Session,
    tenant: TenantRecord,
    dataset: DatasetDetail,
    columns: list[str],
    ai: AI,
) -> tuple[dict[str, Any], str]:
    """One AI suggestion, or the deterministic fallback, always normalised."""
    target = _target(session, tenant.id)
    if target is not None:
        briefing = {
            "dataset": dataset.name,
            "columns": columns,
            "period_days": dataset.period_days,
        }
        try:
            suggestion = ai.suggest_chart(briefing, target)
            config = _normalise_config(suggestion.model_dump(), columns)
            return (
                config,
                suggestion.reason
                or "This type reads well for the Dataset's columns.",
            )
        except AppError:
            pass
    suggestion = _fallback(columns)
    return (
        _normalise_config(suggestion.model_dump(), columns),
        "Suggested from the columns.",
    )


def _columns(
    session: Session,
    tenant: TenantRecord,
    dataset: DatasetDetail,
    connector_factory: ConnectorFactory,
) -> list[str]:
    live = rerun_template(
        session,
        tenant,
        dataset.query_template,
        dataset.period_days,
        connector_factory=connector_factory,
        today=_today(),
    )
    return live.columns


def _summary(record: ChartSummary) -> ChartSummaryResponse:
    return ChartSummaryResponse(
        id=record.id,
        name=record.name,
        dataset_id=record.dataset_id,
        dataset_name=record.dataset_name,
        type=record.chart_type,
        dashboards=list(record.dashboards),
    )


def _detail(record: ChartDetail) -> ChartResponse:
    return ChartResponse(
        id=record.id,
        name=record.name,
        dataset_id=record.dataset_id,
        dataset_name=record.dataset_name,
        type=record.config.get("type", ""),
        dashboards=list(record.dashboards),
        config=record.config,
    )


def _require_dataset(
    session: Session, tenant: TenantRecord, dataset_id: UUID, user_id: UUID
) -> DatasetDetail:
    dataset = get_dataset_detail(session, tenant.id, dataset_id, user_id)
    if dataset is None:
        raise AppError("not_found", _DATASET_NOT_FOUND, 404)
    return dataset


@router.get("", response_model=list[ChartSummaryResponse])
def read_charts(
    identity: UserRecord = Depends(require_user),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> list[ChartSummaryResponse]:
    """The caller's Charts, newest first. No rows: previews fetch separately."""
    return [
        _summary(record)
        for record in list_charts(session, tenant.id, identity.id)
    ]


@router.post("", response_model=ChartResponse, status_code=201)
def create_one_chart(
    body: ChartCreateRequest,
    identity: UserRecord = Depends(require_user),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
    connector_factory: ConnectorFactory = Depends(get_connector_factory),
) -> ChartResponse:
    """Create a Chart on one of the caller's saved Datasets."""
    name = body.name.strip()
    if not name:
        raise AppError(
            "chart_name_required", _NAME_REQUIRED, 400, {"name": _NAME_REQUIRED}
        )
    dataset = _require_dataset(
        session, tenant, body.dataset_id, identity.id
    )
    columns = _columns(session, tenant, dataset, connector_factory)
    config = _normalise_config(body.config, columns)
    if chart_name_taken(session, tenant.id, identity.id, name):
        raise AppError(
            "chart_name_taken", _NAME_TAKEN, 409, {"name": _NAME_TAKEN}
        )

    try:
        chart_id = create_chart(
            session,
            tenant.id,
            user_id=identity.id,
            dataset_id=body.dataset_id,
            name=name,
            config=config,
        )
        session.commit()
    except IntegrityError:
        session.rollback()
        raise AppError(
            "chart_name_taken", _NAME_TAKEN, 409, {"name": _NAME_TAKEN}
        ) from None
    if chart_id is None:
        raise AppError(
            "chart_name_taken", _NAME_TAKEN, 409, {"name": _NAME_TAKEN}
        )

    created = get_chart(session, tenant.id, chart_id, identity.id)
    if created is None:  # cannot happen after a successful insert
        raise AppError("not_found", _NOT_FOUND, 404)
    return _detail(created)


@router.get("/{chart_id}", response_model=ChartResponse)
def read_one_chart(
    chart_id: UUID,
    identity: UserRecord = Depends(require_user),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> ChartResponse:
    """One of the caller's Charts with its configuration."""
    record = get_chart(session, tenant.id, chart_id, identity.id)
    if record is None:
        raise AppError("not_found", _NOT_FOUND, 404)
    return _detail(record)


@router.get("/{chart_id}/data", response_model=ChartDataResponse)
def read_chart_data(
    chart_id: UUID,
    identity: UserRecord = Depends(require_user),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
    connector_factory: ConnectorFactory = Depends(get_connector_factory),
) -> ChartDataResponse:
    """Live rows for the preview. Re-runs the Dataset; never calls the AI."""
    record = get_chart(session, tenant.id, chart_id, identity.id)
    if record is None:
        raise AppError("not_found", _NOT_FOUND, 404)
    dataset = _require_dataset(
        session, tenant, record.dataset_id, identity.id
    )
    live = rerun_template(
        session,
        tenant,
        dataset.query_template,
        dataset.period_days,
        connector_factory=connector_factory,
        today=_today(),
    )
    return ChartDataResponse(
        columns=live.columns,
        rows=live.rows,
        dataset_name=dataset.name,
        period_days=dataset.period_days,
        config=record.config,
    )


@router.put("/{chart_id}", response_model=ChartResponse)
def update_one_chart(
    chart_id: UUID,
    body: ChartUpdateRequest,
    identity: UserRecord = Depends(require_user),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
    connector_factory: ConnectorFactory = Depends(get_connector_factory),
    ai: AI = Depends(get_ai),
) -> ChartResponse:
    """Change the title, Dataset or configuration; a new Dataset resets it."""
    record = get_chart(session, tenant.id, chart_id, identity.id)
    if record is None:
        raise AppError("not_found", _NOT_FOUND, 404)

    dataset_id = body.dataset_id or record.dataset_id
    dataset = _require_dataset(session, tenant, dataset_id, identity.id)
    columns = _columns(session, tenant, dataset, connector_factory)

    if dataset_id != record.dataset_id:
        config, _ = _suggest(session, tenant, dataset, columns, ai)
        name = record.name
        if body.name is not None:
            name = body.name.strip()
        elif record.name.casefold() == record.dataset_name.casefold():
            name = dataset.name
    else:
        config = (
            _normalise_config(body.config, columns)
            if body.config is not None
            else record.config
        )
        name = body.name.strip() if body.name is not None else record.name

    if not name:
        raise AppError(
            "chart_name_required", _NAME_REQUIRED, 400, {"name": _NAME_REQUIRED}
        )
    if chart_name_taken(
        session, tenant.id, identity.id, name, exclude_id=chart_id
    ):
        raise AppError(
            "chart_name_taken", _NAME_TAKEN, 409, {"name": _NAME_TAKEN}
        )

    try:
        if not update_chart(
            session,
            tenant.id,
            chart_id,
            identity.id,
            dataset_id=dataset_id,
            name=name,
            config=config,
        ):
            raise AppError("not_found", _NOT_FOUND, 404)
        session.commit()
    except IntegrityError:
        session.rollback()
        raise AppError(
            "chart_name_taken", _NAME_TAKEN, 409, {"name": _NAME_TAKEN}
        ) from None

    updated = get_chart(session, tenant.id, chart_id, identity.id)
    if updated is None:  # cannot happen after a successful update
        raise AppError("not_found", _NOT_FOUND, 404)
    return _detail(updated)


@router.delete("/{chart_id}", response_model=ChartDeleteResponse)
def delete_one_chart(
    chart_id: UUID,
    identity: UserRecord = Depends(require_user),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> ChartDeleteResponse:
    """Delete a Chart and its Dashboard items; never the Dataset."""
    record = get_chart(session, tenant.id, chart_id, identity.id)
    if record is None:
        raise AppError("not_found", _NOT_FOUND, 404)
    removed_from = record.dashboards
    if not delete_chart(session, tenant.id, chart_id, identity.id):
        raise AppError("not_found", _NOT_FOUND, 404)
    session.commit()
    return ChartDeleteResponse(removed_from=list(removed_from))


@router.post("/suggest", response_model=ChartSuggestionResponse)
def suggest_chart(
    body: ChartSuggestionRequest,
    identity: UserRecord = Depends(require_user),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
    connector_factory: ConnectorFactory = Depends(get_connector_factory),
    ai: AI = Depends(get_ai),
) -> ChartSuggestionResponse:
    """One type suggestion from the Dataset's shape, never its rows."""
    dataset = _require_dataset(
        session, tenant, body.dataset_id, identity.id
    )
    columns = _columns(session, tenant, dataset, connector_factory)
    config, reason = _suggest(session, tenant, dataset, columns, ai)
    return ChartSuggestionResponse(
        type=config["type"], reason=reason, config=config
    )
