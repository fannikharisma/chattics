"""KPI rules that need no database: the Grain scale and period math.

The form, the API and the briefing all import these, so the scale can never
drift between them.
"""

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