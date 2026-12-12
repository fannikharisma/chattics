"""The one place the app reads the wall clock."""

from datetime import date


def today() -> date:
    return date.today()
