"""Conversations: create, list, read, ask, and the Assumption verdict.

Every lookup is Tenant-scoped and owner-scoped inside ``repo``. A Conversation
that is not the caller's is a 404, never a 403, so nothing leaks.
"""

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.ai import AI, ChartSuggestion, get_ai
from app.auth import get_tenant_context, require_user
from app.connectors import ConnectorFactory, get_connector_factory
from app.db import get_session
from app.errors import AppError
from app.pipeline import Answer, answer_question
from app.repo import (
    TenantRecord,
    UserRecord,
    create_conversation,
    get_conversation,
    get_message,
    list_conversations,
    list_messages,
    set_verdict,
)

router = APIRouter(prefix="/api", tags=["conversations"])

_NOT_FOUND_MESSAGE = "This Conversation was not found."
_QUESTION_MESSAGE = "Type a Question first."
_VERDICT_NOT_ALLOWED = "Only an Assumption can be answered Yes or No."
_VERDICT_RECORDED = "You already answered this Assumption."

_VERDICTS = {"yes": "confirmed", "no": "rejected"}


class ConversationSummaryResponse(BaseModel):
    id: UUID
    title: str
    updated_at: datetime


class ConversationCreatedResponse(BaseModel):
    id: UUID


class MessageResponse(BaseModel):
    id: UUID
    role: Literal["user", "assistant"]
    kind: Literal[
        "question", "clarification", "assumption", "kpi_note", "result"
    ]
    text: str | None = None
    kpi_name: str | None = None
    columns: list[str] = Field(default_factory=list)
    row_count: int | None = None
    chart_suggestion: ChartSuggestion | None = None
    verdict: Literal["no_answer", "confirmed", "rejected", "kpi_matched"] | None = None
    created_at: datetime


class AskRequest(BaseModel):
    question: str = ""


class AnswerResponse(BaseModel):
    kind: Literal["answer", "kpi", "clarification"]
    message_id: UUID
    assumption: str | None = None
    kpi_name: str | None = None
    clarification: str | None = None
    chart_suggestion: ChartSuggestion | None = None
    columns: list[str] = Field(default_factory=list)
    rows: list[list[Any]] = Field(default_factory=list)
    row_count: int = 0
    trimmed: bool = False


class VerdictRequest(BaseModel):
    verdict: Literal["yes", "no"]


class VerdictResponse(BaseModel):
    verdict: Literal["confirmed", "rejected"]


def _message_response(record) -> MessageResponse:
    content = record.content or {}
    return MessageResponse(
        id=record.id,
        role=record.role,
        kind=record.kind,
        text=content.get("text"),
        kpi_name=content.get("kpi_name"),
        columns=content.get("columns") or [],
        row_count=content.get("row_count"),
        chart_suggestion=content.get("chart_suggestion"),
        verdict=record.verdict,
        created_at=record.created_at,
    )


def _answer_response(answer: Answer) -> AnswerResponse:
    return AnswerResponse(
        kind=answer.kind,
        message_id=answer.message_id,
        assumption=answer.assumption,
        kpi_name=answer.kpi_name,
        clarification=answer.clarification,
        chart_suggestion=answer.chart_suggestion,
        columns=answer.columns,
        rows=answer.rows,
        row_count=answer.row_count,
        trimmed=answer.trimmed,
    )


@router.get("/conversations", response_model=list[ConversationSummaryResponse])
def read_conversations(
    identity: UserRecord = Depends(require_user),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> list[ConversationSummaryResponse]:
    return [
        ConversationSummaryResponse(
            id=summary.id, title=summary.title, updated_at=summary.updated_at
        )
        for summary in list_conversations(session, tenant.id, identity.id)
    ]


@router.post(
    "/conversations", response_model=ConversationCreatedResponse, status_code=201
)
def create_new_conversation(
    identity: UserRecord = Depends(require_user),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> ConversationCreatedResponse:
    conversation_id = create_conversation(session, tenant.id, identity.id)
    session.commit()
    return ConversationCreatedResponse(id=conversation_id)


@router.get(
    "/conversations/{conversation_id}", response_model=list[MessageResponse]
)
def read_conversation(
    conversation_id: UUID,
    identity: UserRecord = Depends(require_user),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> list[MessageResponse]:
    conversation = get_conversation(
        session, tenant.id, conversation_id, identity.id
    )
    if conversation is None:
        raise AppError("not_found", _NOT_FOUND_MESSAGE, 404)
    return [
        _message_response(record)
        for record in list_messages(session, tenant.id, conversation.id, identity.id)
    ]


@router.post(
    "/conversations/{conversation_id}/messages", response_model=AnswerResponse
)
def ask_question(
    conversation_id: UUID,
    body: AskRequest,
    identity: UserRecord = Depends(require_user),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
    ai: AI = Depends(get_ai),
    connector_factory: ConnectorFactory = Depends(get_connector_factory),
) -> AnswerResponse:
    question = body.question.strip()
    if not question:
        raise AppError(
            "question_required", _QUESTION_MESSAGE, 400,
            {"question": _QUESTION_MESSAGE},
        )
    conversation = get_conversation(
        session, tenant.id, conversation_id, identity.id
    )
    if conversation is None:
        raise AppError("not_found", _NOT_FOUND_MESSAGE, 404)
    return _answer_response(
        answer_question(
            session,
            tenant,
            identity,
            conversation,
            question,
            ai=ai,
            connector_factory=connector_factory,
            today=date.today(),
        )
    )


@router.post(
    "/messages/{message_id}/assumption-verdict", response_model=VerdictResponse
)
def record_assumption_verdict(
    message_id: UUID,
    body: VerdictRequest,
    identity: UserRecord = Depends(require_user),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> VerdictResponse:
    message = get_message(session, tenant.id, message_id, identity.id)
    if message is None:
        raise AppError("not_found", _NOT_FOUND_MESSAGE, 404)
    if message.kind != "assumption":
        raise AppError("verdict_not_allowed", _VERDICT_NOT_ALLOWED, 409)
    if message.verdict != "no_answer":
        raise AppError("verdict_already_recorded", _VERDICT_RECORDED, 409)

    verdict = _VERDICTS[body.verdict]
    if not set_verdict(session, tenant.id, message_id, identity.id, verdict):
        # Another request won the race between the read and the update.
        raise AppError("verdict_already_recorded", _VERDICT_RECORDED, 409)
    session.commit()
    return VerdictResponse(verdict=verdict)