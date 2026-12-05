"""Period resolution — pure checks. No HTTP, no database."""

from datetime import date, timedelta

import pytest

from app.errors import AppError
from app.periods import resolve_period, substitute_period, trim_note

_TODAY = date(2026, 12, 5)
_MAXIMUM = 730
_DEFAULT = 365


def test_named_period_is_used_as_is():
    start, end, trimmed = resolve_period(
        30, _MAXIMUM, _TODAY, default_days=_DEFAULT
    )

    assert end == _TODAY
    assert (end - start).days == 30
    assert trimmed is False


def test_no_period_uses_the_default():
    start, end, trimmed = resolve_period(
        None, _MAXIMUM, _TODAY, default_days=_DEFAULT
    )

    assert (end - start).days == _DEFAULT
    assert trimmed is False


def test_over_long_period_is_trimmed():
    start, end, trimmed = resolve_period(
        1825, _MAXIMUM, _TODAY, default_days=_DEFAULT
    )

    assert (end - start).days == _MAXIMUM
    assert trimmed is True


def test_exactly_the_maximum_is_not_trimmed():
    _, _, trimmed = resolve_period(
        _MAXIMUM, _MAXIMUM, _TODAY, default_days=_DEFAULT
    )

    assert trimmed is False


def test_zero_days_becomes_one_day():
    start, end, _ = resolve_period(0, _MAXIMUM, _TODAY, default_days=_DEFAULT)

    assert (end - start).days == 1


def test_both_placeholders_are_replaced():
    query = "select 1 where d between {{period_start}} and {{period_end}}"

    result = substitute_period(query, _TODAY - timedelta(days=30), _TODAY)

    assert result == "select 1 where d between '2026-11-05' and '2026-12-05'"


def test_one_placeholder_is_rejected():
    with pytest.raises(AppError) as raised:
        substitute_period(
            "select 1 where d >= {{period_start}}", _TODAY, _TODAY
        )

    assert raised.value.code == "invalid_period_placeholders"
    assert raised.value.status == 422


def test_query_without_placeholders_is_untouched():
    query = "select count(*) from dim_vendor"

    assert substitute_period(query, _TODAY, _TODAY) == query


def test_trim_note_names_the_allowed_days():
    assert trim_note(730) == (
        "This Question covers more time than your company allows, so the data "
        "was limited to the last 730 days."
    )