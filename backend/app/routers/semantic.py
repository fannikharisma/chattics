"""The Semantic Layer: the Data Source's tables described in business terms."""

from typing import Literal, cast
from uuid import UUID

from fastapi import APIRouter, Depends, File, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import get_tenant_context, require_tenant_admin
from app.db import get_session
from app.errors import AppError
from app.repo import (
    SemanticJoinWrite,
    SemanticTableDetail,
    SemanticTableRecord,
    TenantRecord,
    UserRecord,
    count_kpis,
    get_data_source,
    get_semantic_table_detail,
    get_semantic_table_names,
    list_kpi_export_details,
    list_semantic_tables,
    list_workbook_columns,
    replace_semantic_table,
    sync_semantic_tables,
    apply_workbook,
    get_tenant_settings,
)
from app.workbook import JOIN_SEPARATOR, build_workbook
from app.workbook_import import WorkbookUnreadable, parse_workbook

router = APIRouter(prefix="/api/semantic", tags=["semantic"])

SemanticStatus = Literal["needs_work", "described"]


class SemanticJoinResponse(BaseModel):
    to_table_id: UUID | None
    to_table: str
    from_columns: list[str]
    to_columns: list[str]


class SemanticColumnResponse(BaseModel):
    id: UUID
    name: str
    meaning: str


class SemanticTableResponse(BaseModel):
    id: UUID
    name: str
    meaning: str
    grain: str
    joins: list[SemanticJoinResponse]
    column_count: int
    columns_described: int
    status: SemanticStatus

class WorkbookImportResponse(BaseModel):
    tables: int
    kpis: int

class SemanticTableDetailResponse(SemanticTableResponse):
    columns: list[SemanticColumnResponse]


class SemanticProgressResponse(BaseModel):
    described: int
    total: int


class SemanticTabsResponse(BaseModel):
    tables: int
    kpis: int


class SemanticTablesResponse(BaseModel):
    tables: list[SemanticTableResponse]
    progress: SemanticProgressResponse
    tabs: SemanticTabsResponse


class SemanticJoinUpdate(BaseModel):
    to_table_id: UUID | None = None
    from_columns: list[str] = Field(default_factory=list)
    to_columns: list[str] = Field(default_factory=list)


class SemanticColumnUpdate(BaseModel):
    column_id: UUID
    meaning: str | None = None


class SemanticTableUpdate(BaseModel):
    meaning: str
    grain: str
    joins: list[SemanticJoinUpdate] = Field(default_factory=list)
    columns: list[SemanticColumnUpdate]


def _invalid(field: str, message: str) -> AppError:
    return AppError(
        "validation_error",
        "Some fields need your attention.",
        422,
        {field: message},
    )


def _not_found() -> AppError:
    return AppError("not_found", "This table could not be found.", 404)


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


def _detail_response(record: SemanticTableDetail) -> SemanticTableDetailResponse:
    return SemanticTableDetailResponse(
        **_table_response(record).model_dump(),
        columns=[
            SemanticColumnResponse(
                id=column.id,
                name=column.name,
                meaning=column.meaning or "",
            )
            for column in record.columns
        ],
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
        tabs=SemanticTabsResponse(
            tables=len(records),
            kpis=count_kpis(session, tenant.id),
        ),
    )


@router.get("/workbook")
def download_workbook(
    _identity: UserRecord = Depends(require_tenant_admin),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> Response:
    """Download the whole Semantic Layer as one six-sheet workbook."""
    tables = list_semantic_tables(session, tenant.id)
    columns = list_workbook_columns(session, tenant.id)
    kpis = list_kpi_export_details(session, tenant.id)

    rows: dict[str, list[tuple[object, ...]]] = {
        "Tables": [
            (table.name, table.meaning or "", table.grain or "")
            for table in tables
        ],
        "Relationships": [
            (
                table.name,
                JOIN_SEPARATOR.join(join.from_columns),
                join.to_table,
                JOIN_SEPARATOR.join(join.to_columns),
            )
            for table in tables
            for join in table.joins
        ],
        "Columns": [
            (column.table, column.column, column.meaning or "")
            for column in columns
        ],
        "KPIs": [
            (
                kpi.name,
                kpi.also_called or "",
                kpi.description or "",
                kpi.grain,
                kpi.time_column,
                kpi.formula,
                kpi.default_period_days,
                kpi.unit or "",
            )
            for kpi in kpis
        ],
        "KPI inputs": [
            (kpi.name, item.label, item.source_type, item.source_name)
            for kpi in kpis
            for item in kpi.inputs
        ],
        "KPI rules": [
            (kpi.name, rule)
            for kpi in kpis
            for rule in kpi.rules
        ],
    }

    return Response(
        content=build_workbook(rows),
        media_type=(
            "application/vnd.openxmlformats-officedocument"
            ".spreadsheetml.sheet"
        ),
        headers={
            "Content-Disposition": (
                'attachment; filename="chattics-semantic-layer.xlsx"'
            )
        },
    )

@router.post("/workbook", response_model=WorkbookImportResponse)
async def upload_workbook(
    file: UploadFile = File(...),
    _identity: UserRecord = Depends(require_tenant_admin),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> WorkbookImportResponse:
    """Validate the whole workbook, then apply it or change nothing."""
    content = await file.read()

    tables = list_semantic_tables(session, tenant.id)
    columns = list_workbook_columns(session, tenant.id)
    existing_kpis = list_kpi_export_details(session, tenant.id)

    table_columns = {table.name: set() for table in tables}
    for column in columns:
        table_columns.setdefault(column.table, set()).add(column.column)

    kpi_names = {
        kpi.name.casefold(): kpi.name for kpi in existing_kpis
    }
    kpi_grains = {
        kpi.name.casefold(): kpi.grain for kpi in existing_kpis
    }
    kpi_edges = {
        kpi.name.casefold(): tuple(
            item.source_name
            for item in kpi.inputs
            if item.source_type == "kpi"
        )
        for kpi in existing_kpis
    }
    maximum = get_tenant_settings(session, tenant.id).maximum_period_days

    try:
        parsed = parse_workbook(
            content,
            table_columns=table_columns,
            kpi_names=kpi_names,
            kpi_grains=kpi_grains,
            kpi_edges=kpi_edges,
            maximum_period_days=maximum,
        )
    except WorkbookUnreadable:
        raise AppError(
            "workbook_unreadable",
            "This file is not a readable Excel workbook. Download the "
            "workbook and try again.",
            422,
        ) from None

    if parsed.issues:
        raise AppError(
            "workbook_invalid",
            "Nothing was imported. Fix the listed rows and upload again.",
            422,
            issues=[issue.as_dict() for issue in parsed.issues],
        )

    try:
        apply_workbook(session, tenant.id, parsed)
        session.commit()
    except Exception:
        session.rollback()
        raise AppError(
            "workbook_import_failed",
            "The workbook could not be imported. Nothing was changed. "
            "Please try again.",
            500,
        ) from None

    return WorkbookImportResponse(
        tables=len(parsed.tables),
        kpis=len(parsed.kpis),
    )

@router.get("/tables/{table_id}", response_model=SemanticTableDetailResponse)
def read_semantic_table(
    table_id: UUID,
    _identity: UserRecord = Depends(require_tenant_admin),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> SemanticTableDetailResponse:
    record = get_semantic_table_detail(session, tenant.id, table_id)
    if record is None:
        raise _not_found()
    return _detail_response(record)


@router.put("/tables/{table_id}", response_model=SemanticTableDetailResponse)
def save_semantic_table(
    table_id: UUID,
    payload: SemanticTableUpdate,
    _identity: UserRecord = Depends(require_tenant_admin),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> SemanticTableDetailResponse:
    table = get_semantic_table_detail(session, tenant.id, table_id)
    if table is None:
        raise _not_found()

    meaning = payload.meaning.strip()
    grain = payload.grain.strip()
    if not meaning:
        raise _invalid("meaning", "Add what this table is about.")
    if not grain:
        raise _invalid("grain", "Add the Grain for this table.")

    table_column_ids = {column.id for column in table.columns}
    submitted_ids = [item.column_id for item in payload.columns]
    if len(submitted_ids) != len(set(submitted_ids)):
        raise _invalid("columns", "Each column may appear only once.")
    if set(submitted_ids) != table_column_ids:
        raise _invalid("columns", "Submit every column of this table.")

    target_ids = list(
        {
            join.to_table_id
            for join in payload.joins
            if join.to_table_id is not None
        }
    )
    targets = get_semantic_table_names(session, tenant.id, target_ids)

    join_writes: list[SemanticJoinWrite] = []
    for join in payload.joins:
        if join.to_table_id is None:
            raise _invalid("joins", "Choose a table for every join.")
        target_name = targets.get(join.to_table_id)
        if target_name is None:
            raise _invalid(
                "joins",
                "A join points to a table that is not in this Tenant.",
            )
        from_columns = [column.strip() for column in join.from_columns]
        to_columns = [column.strip() for column in join.to_columns]
        if (
            not from_columns
            or not to_columns
            or not all(from_columns)
            or not all(to_columns)
        ):
            raise _invalid(
                "joins",
                "Add at least one column on each side of the join.",
            )
        if len(from_columns) != len(to_columns):
            raise _invalid(
                "joins",
                "Use the same number of columns on both sides of the join.",
            )
        join_writes.append(
            SemanticJoinWrite(
                from_columns=tuple(from_columns),
                to_table=target_name,
                to_columns=tuple(to_columns),
            )
        )

    column_meanings = [
        (item.column_id, (item.meaning or "").strip())
        for item in payload.columns
    ]

    try:
        replace_semantic_table(
            session,
            tenant.id,
            table_id,
            table_name=table.name,
            meaning=meaning,
            grain=grain,
            columns=column_meanings,
            joins=join_writes,
        )
        session.commit()
    except Exception:
        session.rollback()
        raise

    saved = get_semantic_table_detail(session, tenant.id, table_id)
    if saved is None:
        raise _not_found()
    return _detail_response(saved)