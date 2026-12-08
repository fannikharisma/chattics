"""The briefing: everything the AI is told about one Question.

The briefing is the only channel from our data to the model. It carries
structure and definitions — never a data row, never a key, never a previous
Query. ``build_briefing`` is pure: no database, no network, no clock read, so a
test can inspect the exact dict the model would receive.
"""

import re
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal
from uuid import UUID

from app.connectors.base import Connector

_GRAIN_PERIOD_DAYS: dict[str, int] = {
    "day": 90,
    "daily": 90,
    "week": 91,
    "weekly": 91,
    "month": 365,
    "monthly": 365,
    "quarter": 365,
    "year": 1825,
    "yearly": 1825,
}
_DEFAULT_GRAIN = "monthly"

_GRAIN_LABELS: dict[str, str] = {
    "day": "Day",
    "daily": "Day",
    "week": "Week",
    "weekly": "Week",
    "month": "Month",
    "monthly": "Month",
    "quarter": "Quarter",
    "year": "Year",
    "yearly": "Year",
}

# Longest grain first: a Question naming several grains gets the widest span.
_GRAIN_WORDS: tuple[tuple[str, str], ...] = (
    ("yearly", r"\b(year|years|yearly|annual|annually)\b"),
    ("monthly", r"\b(month|months|monthly)\b"),
    ("weekly", r"\b(week|weeks|weekly)\b"),
    ("daily", r"\b(day|days|daily)\b"),
)


@dataclass(frozen=True, slots=True)
class TenantContext:
    """The Tenant a Question is asked in, and its Maximum Period rule.

    Only ``maximum_period_days`` reaches the briefing; ``id`` is here so the
    pipeline can attribute or log a briefing without passing a second argument.
    """

    id: UUID
    maximum_period_days: int


@dataclass(frozen=True, slots=True)
class BriefingSettings:
    """Inputs that are not Tenant data. A field added later changes no signature."""

    today: date


@dataclass(frozen=True, slots=True)
class SemanticColumn:
    name: str
    meaning: str | None


@dataclass(frozen=True, slots=True)
class SemanticJoin:
    from_columns: tuple[str, ...]
    to_table: str
    to_columns: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SemanticTable:
    name: str
    meaning: str | None
    grain: str | None
    columns: tuple[SemanticColumn, ...]
    joins: tuple[SemanticJoin, ...] = ()


@dataclass(frozen=True, slots=True)
class SemanticLayer:
    """The Tenant's Described tables. Empty until ticket 08 loads them."""

    tables: tuple[SemanticTable, ...] = ()


@dataclass(frozen=True, slots=True)
class KpiBrief:
    """One saved KPI. Empty until ticket 09 loads them."""

    name: str
    grain: str
    time_column: str
    formula: str
    also_called: str | None = None
    description: str | None = None
    unit: str | None = None
    default_period_days: int | None = None
    inputs: tuple[str, ...] = ()
    rules: tuple[str, ...] = ()
    id: UUID | None = None


@dataclass(frozen=True, slots=True)
class ConversationBrief:
    """What a follow-up may reuse: the last assistant turn's Question, columns,
    kind, and a Clarification when that turn was one. Never rows, never the Query."""

    previous_question: str | None = None
    previous_columns: tuple[str, ...] = ()
    previous_kind: Literal["table", "kpi", "clarification"] | None = None
    previous_kpi_name: str | None = None
    previous_clarification: str | None = None


def grain_for(question: str) -> str:
    """The time grain a Question mentions; monthly when it mentions none."""
    words = question.lower()
    for grain, pattern in _GRAIN_WORDS:
        if re.search(pattern, words):
            return grain
    return _DEFAULT_GRAIN


def default_period_for_question(question: str, maximum_period_days: int) -> int:
    """The Default Period for a Question, never longer than the Maximum Period."""
    return min(_GRAIN_PERIOD_DAYS[grain_for(question)], maximum_period_days)


def kpi_default_period_days(kpi: KpiBrief, maximum_period_days: int) -> int:
    """A KPI's own Default Period, else its grain's, clamped to the maximum."""
    own = kpi.default_period_days or _GRAIN_PERIOD_DAYS.get(
        kpi.grain, _GRAIN_PERIOD_DAYS[_DEFAULT_GRAIN]
    )
    return min(own, maximum_period_days)

def kpi_sentences(kpi: KpiBrief, maximum_period_days: int) -> list[str]:
    """The KPI as plain sentences. Ticket 09's screen reuses this, never a copy."""
    sentences = [f"Name: {kpi.name}"]
    if kpi.also_called:
        sentences.append(f"Also called: {kpi.also_called}")
    if kpi.description:
        sentences.append(f"What it means: {kpi.description}")
    sentences.append(f"Compare at: {_GRAIN_LABELS.get(kpi.grain, kpi.grain)}")
    sentences.append(f"Time column: {kpi.time_column}")
    sentences.append(f"Formula: {kpi.formula}")
    if kpi.unit:
        sentences.append(f"Unit: {kpi.unit}")
    sentences.append(f"Default period: {kpi_default_period_days(kpi, maximum_period_days)} days")
    sentences.extend(f"Input: {item}" for item in kpi.inputs)
    sentences.extend(f"Rule: {rule}" for rule in kpi.rules)
    return sentences

AI_SEES_NO_ROWS = "The AI sees this text and never rows of data."

def kpi_ai_reading(kpi: KpiBrief, maximum_period_days: int) -> str:
    """The exact text the AI receives for this KPI, and the panel shows."""
    return "\n".join(
        [*kpi_sentences(kpi, maximum_period_days), AI_SEES_NO_ROWS]
    )

def _table_dict(table: SemanticTable) -> dict[str, Any]:
    return {
        "name": table.name,
        "meaning": table.meaning,
        "grain": table.grain,
        "columns": [
            {"name": column.name, "meaning": column.meaning}
            for column in table.columns
        ],
        "joins": [
            {
                "from_columns": list(join.from_columns),
                "to_table": join.to_table,
                "to_columns": list(join.to_columns),
            }
            for join in table.joins
        ],
    }


def _kpi_dict(kpi: KpiBrief, maximum_period_days: int) -> dict[str, Any]:
    return {
        "name": kpi.name,
        "also_called": kpi.also_called,
        "description": kpi.description,
        "grain": kpi.grain,
        "time_column": kpi.time_column,
        "formula": kpi.formula,
        "unit": kpi.unit,
        "default_period_days": kpi_default_period_days(kpi, maximum_period_days),
        "inputs": list(kpi.inputs),
        "rules": list(kpi.rules),
        "sentences": kpi_sentences(kpi, maximum_period_days),
        "ai_reading": kpi_ai_reading(kpi, maximum_period_days),
    }


def build_briefing(
    tenant_context: TenantContext,
    conversation: ConversationBrief | None,
    question: str,
    data_source: Connector,
    semantic: SemanticLayer,
    kpis: list[KpiBrief],
    settings: BriefingSettings,
) -> dict[str, Any]:
    """Everything the AI may know about this Question, and nothing else."""
    maximum = tenant_context.maximum_period_days
    previous_result = None
    if conversation is not None and conversation.previous_question:
        previous_result = {
            "question": conversation.previous_question,
            "columns": list(conversation.previous_columns),
            "kind": conversation.previous_kind,
            "kpi_name": conversation.previous_kpi_name,
            "clarification": conversation.previous_clarification,
        }
    return {
        "today": settings.today.isoformat(),
        "dialect": data_source.dialect(),
        "maximum_period_days": maximum,
        "default_period_days": default_period_for_question(question, maximum),
        "tables": [_table_dict(table) for table in semantic.tables],
        "kpis": [_kpi_dict(kpi, maximum) for kpi in kpis],
        "previous_result": previous_result,
        "question": question,
    }
