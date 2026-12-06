"""The Semantic Layer: the Data Source's tables described in business terms."""

from typing import Literal, cast
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth import get_tenant_context, require_tenant_admin
from app.db import get_session
from app.repo import (
    SemanticTableRecord,
    TenantRecord,
    UserRecord,
    get_data_source,
    list_semantic_tables,
    sync_semantic_tables,
)

router = APIRouter(prefix="/api/semantic", tags=["semantic"])

SemanticStatus = Literal["needs_work", "described"]


class SemanticJoinResponse(BaseModel):
    to_table_id: UUID | None
    to_table: str
    from_columns: list[str]
    to_columns: list[str]


class SemanticTableResponse(BaseModel):
    id: UUID
    name: str
    meaning: str
    grain: str
    joins: list[SemanticJoinResponse]
    column_count: int
    columns_described: int
    status: SemanticStatus


class SemanticProgressResponse(BaseModel):
    described: int
    total: int


class SemanticTablesResponse(BaseModel):
    tables: list[SemanticTableResponse]
    progress: SemanticProgressResponse


def _table_response(record: SemanticTableRecord) -> SemanticTableResponse:
    return SemanticTableResponse(
        id=record.id,
        name=record.name,
        meaning=record.meaning or "",
        grain=record.grain or "",
        joins=[
            SemanticJoinResponse(
                to_table_id=join.to_table_id,
                to_table=join.to_table,
                from_columns=list(join.from_columns),
                to_columns=list(join.to_columns),
            )
            for join in record.joins
        ],
        column_count=record.column_count,
        columns_described=record.columns_described,
        status=cast(SemanticStatus, record.status),
    )


@router.get("/tables", response_model=SemanticTablesResponse)
def read_semantic_tables(
    _identity: UserRecord = Depends(require_tenant_admin),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> SemanticTablesResponse:
    """List the Tenant's tables, importing structure items seen for the first time."""
    data_source = get_data_source(session, tenant.id)
    if data_source is not None:
        try:
            sync_semantic_tables(session, tenant.id, data_source.last_structure)
            session.commit()
        except Exception:
            session.rollback()
            raise

    records = list_semantic_tables(session, tenant.id)
    return SemanticTablesResponse(
        tables=[_table_response(record) for record in records],
        progress=SemanticProgressResponse(
            described=sum(record.status == "described" for record in records),
            total=len(records),
        ),
    )