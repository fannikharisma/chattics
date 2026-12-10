"""Datasets: save a Result Table as a private, re-runnable Dataset."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth import get_tenant_context, require_user
from app.db import get_session
from app.errors import AppError
from app.repo import (
    TenantRecord,
    UserRecord,
    create_dataset,
    get_message,
    get_saveable_result,
)

router = APIRouter(prefix="/api/datasets", tags=["datasets"])

_NOT_FOUND = "This message was not found."
_NO_RESULT = "There is no saved result to save as a Dataset."
_NAME_REQUIRED = "Enter a name for this Dataset."
_NAME_TAKEN = "You already have a Dataset with this name. Choose another name."


class DatasetCreateRequest(BaseModel):
    message_id: UUID
    name: str = ""


class DatasetResponse(BaseModel):
    id: UUID
    name: str
    question: str
    period_days: int
    saved_at: datetime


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
        raise AppError("not_found", _NOT_FOUND, 404)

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
