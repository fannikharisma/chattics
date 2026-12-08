"""KPI rules that need no database: scale, validation, and the shape we store.

The form, the API and the briefing all import from here, so the Grain scale,
the Default Period and the validation messages can never drift apart.
"""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from app.errors import AppError

SourceType = Literal["column", "kpi"]

# Finest to coarsest. A lower rank is a finer Grain.
GRAINS: tuple[str, ...] = ("day", "week", "month", "quarter", "year")

# What the Tenant Admin sees in the form and the AI-reading panel.
GRAIN_LABELS: dict[str, str] = {
    "day": "Day",
    "week": "Week",
    "month": "Month",
    "quarter": "Quarter",
    "year": "Year",
}

# The Default Period a KPI uses when its own is empty, in days.
DEFAULT_PERIOD_DAYS: dict[str, int] = {
    "day": 90,
    "week": 91,
    "month": 365,
    "quarter": 365,
    "year": 1825,
}

# Form choices: label -> stored days. Small tuple, no allocation per render.
PERIOD_CHOICES: tuple[tuple[str, int], ...] = (
    ("Last day", 1),
    ("Last week", 7),
    ("Last month", 30),
    ("Last year", 365),
)

_GRAIN_RANK: dict[str, int] = {
    grain: rank for rank, grain in enumerate(GRAINS)
}


@dataclass(frozen=True, slots=True)
class KpiInput:
    """One thing the formula uses: a Semantic Layer column or another KPI."""

    source_type: SourceType
    source_ref: UUID
    label: str


@dataclass(frozen=True, slots=True)
class KpiDefinition:
    """A KPI as the API receives it. Pure: no database, no clock."""

    name: str
    grain: str
    time_column: str
    formula: str
    default_period_days: int | None
    also_called: str | None = None
    description: str | None = None
    unit: str | None = None
    inputs: tuple[KpiInput, ...] = ()
    rules: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class KpiSource:
    """A source row that exists in this Tenant. Columns carry no Grain."""

    kind: SourceType
    id: UUID
    name: str
    grain: str | None = None


def canonical_grain(value: str) -> str | None:
    """The stored Grain, or ``None`` when the text is not on the scale."""
    grain = value.strip().lower()
    return grain if grain in _GRAIN_RANK else None


def grain_is_finer(finer: str, coarser: str) -> bool:
    """True when ``finer`` groups data at a lower level than ``coarser``.

    Both values must already be canonical; the caller validates first.
    """
    return _GRAIN_RANK[finer] < _GRAIN_RANK[coarser]


def default_period_days(grain: str) -> int:
    """The fallback span for a Grain. Unknown values fall back to Month."""
    return DEFAULT_PERIOD_DAYS.get(grain, DEFAULT_PERIOD_DAYS["month"])


def allowed_period_choices(maximum_days: int) -> tuple[tuple[str, int], ...]:
    """Only the form choices that fit inside the Tenant's Maximum Period."""
    return tuple(
        choice for choice in PERIOD_CHOICES if choice[1] <= maximum_days
    )


def _text(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def cleaned(definition: KpiDefinition) -> KpiDefinition:
    """Trim text once, before validation and storage. Blank options become None."""
    return KpiDefinition(
        name=definition.name.strip(),
        grain=definition.grain.strip().lower(),
        time_column=definition.time_column.strip(),
        formula=definition.formula.strip(),
        default_period_days=definition.default_period_days,
        also_called=_text(definition.also_called),
        description=_text(definition.description),
        unit=_text(definition.unit),
        inputs=tuple(
            KpiInput(
                source_type=item.source_type,
                source_ref=item.source_ref,
                label=item.label.strip(),
            )
            for item in definition.inputs
        ),
        rules=tuple(
            rule.strip() for rule in definition.rules if rule.strip()
        ),
    )


def _field_errors(
    definition: KpiDefinition,
    sources: dict[tuple[str, UUID], KpiSource],
) -> dict[str, str]:
    """Shape errors only: no graph, no period cap. Every one is field-level."""
    errors: dict[str, str] = {}
    if not definition.name:
        errors["name"] = "Enter a name for this KPI."
    if canonical_grain(definition.grain) is None:
        errors["grain"] = "Choose what to compare at."
    if not definition.formula:
        errors["formula"] = "Describe the formula in plain words."
    if not definition.time_column:
        errors["time_column"] = "Choose the time column."
    if definition.default_period_days is not None and definition.default_period_days < 1:
        errors["default_period_days"] = "Choose a Default Period of at least 1 day."
    if not definition.inputs:
        errors["inputs"] = "Add at least one input."
    elif any(not item.label for item in definition.inputs):
        errors["inputs"] = "Give every input a name."
    elif any(
        (item.source_type, item.source_ref) not in sources
        for item in definition.inputs
    ):
        errors["inputs"] = (
            "An input points at something that is not in this company's "
            "Semantic Layer."
        )
    return errors


def validate_definition(
    definition: KpiDefinition,
    *,
    maximum_period_days: int,
    duplicate_name: bool,
    sources: dict[tuple[str, UUID], KpiSource],
    kpi_id: UUID | None,
    would_cycle: bool,
) -> None:
    """Raise ``AppError`` for every rule in build guide 09, Step 2.

    Pure: the caller supplies the database facts. Nothing is written here.
    """
    errors = _field_errors(definition, sources)
    if "name" not in errors and duplicate_name:
        raise AppError(
            "duplicate_kpi_name",
            "Another KPI already uses this name.",
            409,
            {"name": "Another KPI already uses this name."},
        )
    if errors:
        raise AppError(
            "validation_error",
            "Some fields need your attention.",
            422,
            errors,
        )

    if kpi_id is not None and any(
        item.source_type == "kpi" and item.source_ref == kpi_id
        for item in definition.inputs
    ):
        raise AppError(
            "self_reference",
            "A KPI cannot use itself. Remove that input.",
            422,
            {"inputs": "A KPI cannot use itself."},
        )

    if would_cycle:
        raise AppError(
            "kpi_cycle",
            "This KPI would end up using itself through other KPIs. "
            "Remove one of the inputs.",
            422,
            {"inputs": "This KPI would use itself through another KPI."},
        )

    grain = canonical_grain(definition.grain)
    if grain is None:  # unreachable: _field_errors already rejected it
        raise AppError("validation_error", "Some fields need your attention.", 422)

    for item in definition.inputs:
        if item.source_type != "kpi":
            continue
        source = sources[("kpi", item.source_ref)]
        if source.grain and grain_is_finer(grain, source.grain):
            label = GRAIN_LABELS.get(source.grain, source.grain)
            raise AppError(
                "grain_too_fine",
                f'"{source.name}" is calculated per {label.lower()}. '
                f"This KPI cannot be finer than that. "
                f"Choose {label.lower()} or coarser.",
                422,
                {
                    "grain": f"Choose {label} or coarser, "
                    f'because it uses "{source.name}".'
                },
            )

    if (
        definition.default_period_days is not None
        and definition.default_period_days > maximum_period_days
    ):
        raise AppError(
            "default_period_too_long",
            f"Your company allows at most {maximum_period_days} days. "
            "Choose that or fewer.",
            422,
            {
                "default_period_days": (
                    f"Use {maximum_period_days} days or fewer."
                )
            },
        )

def input_text(label: str, source_name: str) -> str:
    """One input as the AI reads it: the admin's name, then its source."""
    return f"{label} ← {source_name}"