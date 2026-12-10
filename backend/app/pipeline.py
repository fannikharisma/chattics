"""The one pipeline that turns a Question into an Answer.

The order is fixed and every decision is ours: prerequisites, briefing, AI,
validation, one Query with one retry, then the permanent rows. The AI is
untrusted input at every point; its Query runs only after the periods, the
placeholders and the guard agree on it.
"""

import time
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal
from uuid import UUID

from sqlalchemy.orm import Session

from app.ai import AI, ChartSuggestion, ModelTarget
from app.briefing import (
    BriefingSettings,
    ConversationBrief,
    TenantContext,
    build_briefing,
    kpi_default_period_days,
)
from app.connectors import ConnectorFactory
from app.crypto import decrypt
from app.errors import AppError
from app.periods import resolve_period, substitute_period, trim_note
from app.query_guard import ROW_CAP, guard_query
from app.repo import (
    ConversationRecord,
    DataSourceRecord,
    TenantRecord,
    UserRecord,
    add_message,
    add_query_log,
    get_data_source,
    get_last_assistant_message,
    get_model_settings,
    get_tenant_settings,
    list_kpis,
    load_semantic_layer,
    record_conversation_activity,
    sync_semantic_tables,
)

_DATA_SOURCE_MESSAGE = "Connect a Data Source before asking a Question."
_MODEL_MESSAGE = "Choose and save an AI model before asking a Question."
_QUERY_FAILED_MESSAGE = "The Query could not run. Try asking again in a moment."
_KPI_MISMATCH_MESSAGE = "The Answer did not match a saved KPI. Please ask again."
_RETRY_NOTE = "The first attempt failed, so the Query was run once more."
_RETRY_FAILED_NOTE = (
    "The first attempt failed and the automatic retry also failed."
)
_PREVIOUS_KIND = {
    "assumption": "table",
    "kpi_note": "kpi",
    "clarification": "clarification",
}

def _conversation_brief(
    session: Session, tenant: TenantRecord, conversation: ConversationRecord
) -> ConversationBrief | None:
    """The last answer's reusable shape, or None. Never rows or Query text."""
    last = get_last_assistant_message(session, tenant.id, conversation.id)
    if last is None or last.question is None:
        return None
    kind = _PREVIOUS_KIND.get(last.kind)
    if kind is None:  # clarification, or anything that is not a result
        return None
    content = last.content or {}
    return ConversationBrief(
        previous_question=last.question,
        previous_columns=tuple(content.get("columns") or ()),
        previous_kind=kind,
        previous_kpi_name=content.get("kpi_name"),
        previous_clarification=(
            content.get("text") if kind == "clarification" else None
        ),
    )

@dataclass(frozen=True, slots=True)
class Answer:
    """What the caller may return to the User. Never the Query."""

    kind: Literal["answer", "kpi", "clarification"]
    message_id: UUID
    columns: list[str]
    rows: list[list[Any]]
    assumption: str | None = None
    kpi_name: str | None = None
    clarification: str | None = None
    chart_suggestion: ChartSuggestion | None = None
    row_count: int = 0
    trimmed: bool = False


def _ready(
    session: Session, tenant: TenantRecord
) -> tuple[DataSourceRecord, ModelTarget]:
    """Both prerequisites, checked before anything is written."""
    data_source = get_data_source(session, tenant.id)
    if data_source is None or data_source.status != "connected":
        raise AppError("data_source_not_connected", _DATA_SOURCE_MESSAGE, 409)
    model = get_model_settings(session, tenant.id)
    if (
        model is None
        or model.status != "working"
        or model.provider is None
        or model.model_name is None
        or not model.api_key_encrypted
    ):
        raise AppError("model_not_configured", _MODEL_MESSAGE, 409)
    target = ModelTarget(
        provider=model.provider,
        model_name=model.model_name,
        address=model.address or "",
        api_key=decrypt(model.api_key_encrypted),
    )
    return data_source, target


def table_names(data_source: DataSourceRecord) -> set[str]:
    """The cached structure from the last passing test — no network call."""
    tables = data_source.last_structure.get("tables", [])
    return {table["name"] for table in tables if table.get("name")}


def _named_kpi(kpis, name: str | None):
    if not name:
        return None
    wanted = name.strip().casefold()
    return next((kpi for kpi in kpis if kpi.name.casefold() == wanted), None)

def connection_fields(data_source: DataSourceRecord) -> dict[str, str]:
    """The factory expects the shape the form sent, but the row keeps engine
    and method in their own columns. Put them back before building it."""
    return {
        **data_source.fields,
        "engine": data_source.engine,
        "method": data_source.method,
    }

def answer_question(
    session: Session,
    tenant: TenantRecord,
    user: UserRecord,
    conversation: ConversationRecord,
    question: str,
    *,
    ai: AI,
    connector_factory: ConnectorFactory,
    today: date,
) -> Answer:
    """Run one Question end to end. Commits its own rows."""
    data_source, target = _ready(session, tenant)
    connector = connector_factory(connection_fields(data_source))
    settings = get_tenant_settings(session, tenant.id)
    maximum = settings.maximum_period_days
    kpis = list_kpis(session, tenant.id)
    sync_semantic_tables(session, tenant.id, data_source.last_structure)
    briefing = build_briefing(
        TenantContext(id=tenant.id, maximum_period_days=maximum),
        _conversation_brief(session, tenant, conversation),
        question,
        connector,
        load_semantic_layer(session, tenant.id),
        kpis,
        BriefingSettings(today=today),
    )

    add_message(
        session, tenant.id, conversation.id, "user", "question", {"text": question}
    )
    record_conversation_activity(session, tenant.id, conversation.id, question)
    session.commit()

    # Everything the Query Log will need, filled in as it becomes known.
    log: dict[str, Any] = {
        "question": question,
        "query_text": None,
        "query_template": None,
        "period_days": None,
        "kpi_id": None,
        "assumption_text": None,
        "verdict": "no_answer",
        "result": "failed",
        "row_count": None,
        "duration_ms": None,
        "trimmed": False,
        "retry_note": None,
        "error_message": None,
        "checks": {},
    }

    try:
        answer = ai.answer(briefing, target)

        if answer.kind == "clarification":
            message_id = add_message(
                session,
                tenant.id,
                conversation.id,
                "assistant",
                "clarification",
                {"text": answer.clarification},
            )
            session.commit()
            return Answer(
                kind="clarification",
                message_id=message_id,
                columns=[],
                rows=[],
                clarification=answer.clarification,
            )

        kpi = _named_kpi(kpis, answer.kpi_name) if answer.kind == "kpi" else None
        if answer.kind == "kpi" and kpi is None:
            raise AppError("ai_malformed", _KPI_MISMATCH_MESSAGE, 422)

        if kpi is not None:
            default_days = kpi_default_period_days(kpi, maximum)
        else:
            default_days = briefing["default_period_days"]
            
        start, end, trimmed = resolve_period(
            answer.period_days, maximum, today, default_days=default_days
        )
        days = (end - start).days
        query_template = answer.query_text or ""

        log["query_template"] = query_template
        log["period_days"] = days
        log["trimmed"] = trimmed
        log["kpi_id"] = kpi.id if kpi is not None else None
        log["verdict"] = "kpi_matched" if kpi is not None else "no_answer"

        safe_sql, checks = guard_query(
            substitute_period(query_template, start, end),
            dialect=connector.dialect(),
            allowed_tables=table_names(data_source),
            period_days=days,
            project=data_source.fields.get("project_id", ""),
            dataset=data_source.fields.get("dataset", ""),
        )
        log["query_text"] = safe_sql
        log["checks"] = checks

        started = time.perf_counter()
        connector.dry_run(safe_sql)
        try:
            result = connector.run(safe_sql, ROW_CAP)
            log["result"] = "succeeded"
        except AppError:
            try:
                result = connector.run(safe_sql, ROW_CAP)  # one retry, same Query
                log["result"] = "succeeded_after_retry"
                log["retry_note"] = _RETRY_NOTE
            except AppError:
                log["retry_note"] = _RETRY_FAILED_NOTE
                raise AppError(
                    "query_failed", _QUERY_FAILED_MESSAGE, 500
                ) from None
        log["duration_ms"] = int((time.perf_counter() - started) * 1000)
        log["row_count"] = len(result.rows)

        assumption_text = None
        if answer.kind == "answer":
            assumption_text = answer.assumption or ""
            if trimmed:
                assumption_text = f"{assumption_text} {trim_note(days)}"
            log["assumption_text"] = assumption_text

        content: dict[str, Any] = {
            "columns": result.columns,
            "row_count": len(result.rows),
            "chart_suggestion": (
                answer.chart_suggestion.model_dump()
                if answer.chart_suggestion is not None
                else None
            ),
        }
        if kpi is not None:
            content["kpi_name"] = kpi.name
        else:
            content["text"] = assumption_text

        query_log_id = add_query_log(
            session,
            tenant.id,
            user_id=user.id,
            conversation_id=conversation.id,
            **log,
        )
        message_id = add_message(
            session,
            tenant.id,
            conversation.id,
            "assistant",
            "kpi_note" if kpi is not None else "assumption",
            content,
            query_log_id=query_log_id,
        )
        session.commit()
        return Answer(
            kind=answer.kind,
            message_id=message_id,
            columns=result.columns,
            rows=result.rows,
            assumption=assumption_text,
            kpi_name=kpi.name if kpi is not None else None,
            chart_suggestion=answer.chart_suggestion,
            row_count=len(result.rows),
            trimmed=trimmed,
        )
    except AppError as exc:
        log["error_message"] = exc.message
        add_query_log(
            session,
            tenant.id,
            user_id=user.id,
            conversation_id=conversation.id,
            **log,
        )
        session.commit()
        raise