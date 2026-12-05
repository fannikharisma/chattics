"""Period resolution and trimming.

The AI never writes a date. It writes two placeholders and a number of days;
this module turns them into real ISO dates, caps the span at the Tenant's
Maximum Period, and says whether it had to trim. Pure: the clock is passed in.
"""

from datetime import date, timedelta

from app.errors import AppError

PERIOD_START = "{{period_start}}"
PERIOD_END = "{{period_end}}"

_TRIM_NOTE = (
    "This Question covers more time than your company allows, so the data was "
    "limited to the last {days} days."
)
_PLACEHOLDER_MESSAGE = (
    "This Question's time range could not be applied. Please ask it again."
)


def resolve_period(
    requested_days: int | None,
    maximum_days: int,
    today: date,
    *,
    default_days: int,
) -> tuple[date, date, bool]:
    """The real window for one Query, and whether the Maximum Period trimmed it.

    ``requested_days`` is what the AI read from the Question; ``None`` means the
    Question named no period, so the grain's Default Period applies. The window
    always ends today and is never longer than ``maximum_days``.
    """
    chosen = default_days if requested_days is None else requested_days
    days = max(1, min(chosen, maximum_days))
    return today - timedelta(days=days), today, chosen > maximum_days


def substitute_period(query_text: str, start: date, end: date) -> str:
    """Put the two dates into the Query. Both placeholders, or neither."""
    has_start = PERIOD_START in query_text
    has_end = PERIOD_END in query_text
    if has_start != has_end:
        raise AppError("invalid_period_placeholders", _PLACEHOLDER_MESSAGE, 422)
    if not has_start:
        return query_text
    return query_text.replace(PERIOD_START, f"'{start.isoformat()}'").replace(
        PERIOD_END, f"'{end.isoformat()}'"
    )


def trim_note(days: int) -> str:
    """The sentence added to an Assumption when the Maximum Period trimmed it."""
    return _TRIM_NOTE.format(days=days)
