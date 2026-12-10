"""Dashboards: a User's private 12-column collection of Charts.

Every lookup is Tenant-scoped and owner-scoped inside ``repo``. A Dashboard
that is not the caller's is a 404. Opening a Dashboard never calls the AI; each
card fetches its Chart's live data separately.
"""

from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai import AI, LayoutSuggestion, ModelTarget, get_ai
from app.auth import get_tenant_context, require_user
from app.crypto import decrypt
from app.db import get_session
from app.errors import AppError
from app.layout import fallback_layout, valid_layout
from app.repo import (
    DashboardDetail,
    DashboardItem,
    DashboardSummary,
    TenantRecord,
    UserRecord,
    add_dashboard_item,
    create_dashboard,
    dashboard_name_taken,
    delete_dashboard,
    get_chart,
    get_dashboard,
    get_model_settings,
    list_dashboards,
    move_dashboard_item,
    remove_dashboard_item,
    rename_dashboard,
    resize_dashboard_item,
)

router = APIRouter(prefix="/api/dashboards", tags=["dashboards"])

_NOT_FOUND = "This Dashboard could not be found."
_CHART_NOT_FOUND = "This Chart could not be found."
_ITEM_NOT_FOUND = "This Chart is not on this Dashboard."
_NAME_REQUIRED = "Enter a name for this Dashboard."
_NAME_TAKEN = "You already have a Dashboard with this name. Choose another name."
_ALREADY_ADDED = "This Chart is already on this Dashboard."
_WIDTHS = ("quarter", "third", "half", "full")

Width = Literal["quarter", "third", "half", "full"]


class DashboardCreateRequest(BaseModel):
    name: str = ""


class DashboardRenameRequest(BaseModel):
    name: str = ""


class DashboardItemAddRequest(BaseModel):
    chart_id: UUID


class DashboardItemUpdateRequest(BaseModel):
    position: int | None = None
    width: Width | None = None


class DashboardSummaryResponse(BaseModel):
    id: UUID
    name: str
    updated_at: datetime
    chart_count: int


class DashboardItemResponse(BaseModel):
    item_id: UUID
    chart_id: UUID
    chart_name: str
    chart_type: str
    dataset_name: str
    width: str
    position: int


class DashboardDetailResponse(BaseModel):
    id: UUID
    name: str
    updated_at: datetime
    items: list[DashboardItemResponse]


class LayoutItemResponse(BaseModel):
    item_id: UUID
    position: int
    width: str


class LayoutSuggestionResponse(BaseModel):
    explanation: str
    items: list[LayoutItemResponse]
    fallback_used: bool


def _require(
    session: Session, tenant: TenantRecord, dashboard_id: UUID, user_id: UUID
) -> DashboardDetail:
    record = get_dashboard(session, tenant.id, dashboard_id, user_id)
    if record is None:
        raise AppError("not_found", _NOT_FOUND, 404)
    return record


def _summary(record: DashboardSummary) -> DashboardSummaryResponse:
    return DashboardSummaryResponse(
        id=record.id,
        name=record.name,
        updated_at=record.updated_at,
        chart_count=record.chart_count,
    )


def _item(record: DashboardItem) -> DashboardItemResponse:
    return DashboardItemResponse(
        item_id=record.id,
        chart_id=record.chart_id,
        chart_name=record.chart_name,
        chart_type=record.chart_type,
        dataset_name=record.dataset_name,
        width=record.width,
        position=record.position,
    )


def _detail(record: DashboardDetail) -> DashboardDetailResponse:
    return DashboardDetailResponse(
        id=record.id,
        name=record.name,
        updated_at=record.updated_at,
        items=[_item(item) for item in record.items],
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


def _fallback(record: DashboardDetail) -> list[tuple[UUID, str]]:
    return fallback_layout([(item.id, item.chart_type) for item in record.items])


def _proposal(
    suggestion: LayoutSuggestion, record: DashboardDetail
) -> list[tuple[UUID, str]] | None:
    """Map the AI's titles to item ids; None when the answer is incomplete."""
    by_title = {item.chart_name: item.id for item in record.items}
    if len(suggestion.items) != len(record.items):
        return None
    if {entry.title for entry in suggestion.items} != set(by_title):
        return None
    return [(by_title[entry.title], entry.width) for entry in suggestion.items]


@router.get("", response_model=list[DashboardSummaryResponse])
def read_dashboards(
    identity: UserRecord = Depends(require_user),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> list[DashboardSummaryResponse]:
    """The caller's private Dashboards as tabs."""
    return [
        _summary(record)
        for record in list_dashboards(session, tenant.id, identity.id)
    ]


@router.post("", response_model=DashboardSummaryResponse, status_code=201)
def create_one_dashboard(
    body: DashboardCreateRequest,
    identity: UserRecord = Depends(require_user),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> DashboardSummaryResponse:
    """Create one private Dashboard; names are unique per User."""
    name = body.name.strip()
    if not name:
        raise AppError(
            "dashboard_name_required",
            _NAME_REQUIRED,
            400,
            {"name": _NAME_REQUIRED},
        )
    if dashboard_name_taken(session, tenant.id, identity.id, name):
        raise AppError(
            "dashboard_name_taken", _NAME_TAKEN, 409, {"name": _NAME_TAKEN}
        )
    try:
        dashboard_id = create_dashboard(
            session, tenant.id, user_id=identity.id, name=name
        )
        session.commit()
    except IntegrityError:
        session.rollback()
        raise AppError(
            "dashboard_name_taken", _NAME_TAKEN, 409, {"name": _NAME_TAKEN}
        ) from None
    if dashboard_id is None:
        raise AppError(
            "dashboard_name_taken", _NAME_TAKEN, 409, {"name": _NAME_TAKEN}
        )
    record = get_dashboard(session, tenant.id, dashboard_id, identity.id)
    if record is None:  # cannot happen after a successful insert
        raise AppError("not_found", _NOT_FOUND, 404)
    return DashboardSummaryResponse(
        id=record.id,
        name=record.name,
        updated_at=record.updated_at,
        chart_count=len(record.items),
    )


@router.get("/{dashboard_id}", response_model=DashboardDetailResponse)
def read_dashboard(
    dashboard_id: UUID,
    identity: UserRecord = Depends(require_user),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> DashboardDetailResponse:
    """One Dashboard with its ordered items; card data is fetched separately."""
    return _detail(_require(session, tenant, dashboard_id, identity.id))


@router.patch("/{dashboard_id}", response_model=DashboardSummaryResponse)
def rename_one_dashboard(
    dashboard_id: UUID,
    body: DashboardRenameRequest,
    identity: UserRecord = Depends(require_user),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> DashboardSummaryResponse:
    """Rename one Dashboard; the Charts are untouched."""
    name = body.name.strip()
    if not name:
        raise AppError(
            "dashboard_name_required",
            _NAME_REQUIRED,
            400,
            {"name": _NAME_REQUIRED},
        )
    _require(session, tenant, dashboard_id, identity.id)
    if dashboard_name_taken(
        session, tenant.id, identity.id, name, exclude_id=dashboard_id
    ):
        raise AppError(
            "dashboard_name_taken", _NAME_TAKEN, 409, {"name": _NAME_TAKEN}
        )
    try:
        if not rename_dashboard(
            session, tenant.id, dashboard_id, identity.id, name
        ):
            raise AppError("not_found", _NOT_FOUND, 404)
        session.commit()
    except IntegrityError:
        session.rollback()
        raise AppError(
            "dashboard_name_taken", _NAME_TAKEN, 409, {"name": _NAME_TAKEN}
        ) from None
    record = _require(session, tenant, dashboard_id, identity.id)
    return DashboardSummaryResponse(
        id=record.id,
        name=record.name,
        updated_at=record.updated_at,
        chart_count=len(record.items),
    )


@router.delete("/{dashboard_id}", status_code=204)
def delete_one_dashboard(
    dashboard_id: UUID,
    identity: UserRecord = Depends(require_user),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> None:
    """Delete one Dashboard and its items; the Charts remain."""
    _require(session, tenant, dashboard_id, identity.id)
    if not delete_dashboard(session, tenant.id, dashboard_id, identity.id):
        raise AppError("not_found", _NOT_FOUND, 404)
    session.commit()


@router.post(
    "/{dashboard_id}/items",
    response_model=DashboardItemResponse,
    status_code=201,
)
def add_one_item(
    dashboard_id: UUID,
    body: DashboardItemAddRequest,
    identity: UserRecord = Depends(require_user),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> DashboardItemResponse:
    """Append one of the caller's Charts with its default width."""
    _require(session, tenant, dashboard_id, identity.id)
    if get_chart(session, tenant.id, body.chart_id, identity.id) is None:
        raise AppError("not_found", _CHART_NOT_FOUND, 404)
    try:
        item_id = add_dashboard_item(
            session,
            tenant.id,
            dashboard_id,
            identity.id,
            body.chart_id,
        )
        if item_id is None:
            raise AppError("chart_already_on_dashboard", _ALREADY_ADDED, 409)
        session.commit()
    except IntegrityError:
        session.rollback()
        raise AppError(
            "chart_already_on_dashboard", _ALREADY_ADDED, 409
        ) from None
    record = _require(session, tenant, dashboard_id, identity.id)
    item = next((row for row in record.items if row.id == item_id), None)
    if item is None:  # cannot happen after a successful insert
        raise AppError("not_found", _ITEM_NOT_FOUND, 404)
    return _item(item)


@router.patch(
    "/{dashboard_id}/items/{item_id}", response_model=DashboardItemResponse
)
def update_one_item(
    dashboard_id: UUID,
    item_id: UUID,
    body: DashboardItemUpdateRequest,
    identity: UserRecord = Depends(require_user),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> DashboardItemResponse:
    """Move or resize one item; positions stay unique and contiguous."""
    _require(session, tenant, dashboard_id, identity.id)
    if body.position is None and body.width is None:
        raise AppError(
            "invalid_dashboard_item",
            "Choose a new position or width.",
            400,
        )
    if body.position is not None and not move_dashboard_item(
        session, tenant.id, dashboard_id, identity.id, item_id, body.position
    ):
        raise AppError("not_found", _ITEM_NOT_FOUND, 404)
    if body.width is not None and not resize_dashboard_item(
        session, tenant.id, dashboard_id, identity.id, item_id, body.width
    ):
        raise AppError("not_found", _ITEM_NOT_FOUND, 404)
    session.commit()
    record = _require(session, tenant, dashboard_id, identity.id)
    item = next((row for row in record.items if row.id == item_id), None)
    if item is None:
        raise AppError("not_found", _ITEM_NOT_FOUND, 404)
    return _item(item)


@router.delete("/{dashboard_id}/items/{item_id}", status_code=204)
def remove_one_item(
    dashboard_id: UUID,
    item_id: UUID,
    identity: UserRecord = Depends(require_user),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> None:
    """Remove an item from the Dashboard only; the Chart remains."""
    _require(session, tenant, dashboard_id, identity.id)
    if not remove_dashboard_item(
        session, tenant.id, dashboard_id, identity.id, item_id
    ):
        raise AppError("not_found", _ITEM_NOT_FOUND, 404)
    session.commit()


@router.post(
    "/{dashboard_id}/suggest-layout",
    response_model=LayoutSuggestionResponse,
)
def suggest_layout(
    dashboard_id: UUID,
    identity: UserRecord = Depends(require_user),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
    ai: AI = Depends(get_ai),
) -> LayoutSuggestionResponse:
    """Propose an order and widths; nothing is applied until the client asks."""
    record = _require(session, tenant, dashboard_id, identity.id)
    if not record.items:
        return LayoutSuggestionResponse(
            explanation="This Dashboard has no Charts yet.",
            items=[],
            fallback_used=True,
        )

    explanation: str | None = None
    layout: list[tuple[UUID, str]] | None = None
    target = _target(session, tenant.id)
    if target is not None:
        briefing = {
            "dashboard": record.name,
            "charts": [
                {
                    "title": item.chart_name,
                    "type": item.chart_type,
                    "period_days": item.period_days,
                }
                for item in record.items
            ],
        }
        try:
            suggestion = ai.suggest_layout(briefing, target)
        except AppError:
            suggestion = None
        if suggestion is not None:
            proposal = _proposal(suggestion, record)
            if proposal is not None and valid_layout(
                proposal, [(item.id, item.chart_type) for item in record.items]
            ):
                layout = proposal
                explanation = suggestion.explanation
    fallback_used = layout is None
    if layout is None:
        layout = _fallback(record)
        explanation = "Charts grouped by type, with balanced rows."

    return LayoutSuggestionResponse(
        explanation=explanation,
        items=[
            LayoutItemResponse(
                item_id=item_id, position=position, width=width
            )
            for position, (item_id, width) in enumerate(layout)
        ],
        fallback_used=fallback_used,
    )
