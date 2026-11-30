"""Age arithmetic - pure, clock-free (the caller supplies ``as_of``)."""

from __future__ import annotations

from datetime import date


def age_on(date_of_birth: date, as_of: date) -> int:
    """Completed years on ``as_of``.

    ``as_of.year - dob.year - ((as_of.month, as_of.day) < (dob.month, dob.day))``.
    A 29 Feb birth reaches its birthday on 1 Mar in non-leap years because the
    tuple comparison ``(3, 1) < (2, 29)`` is False while ``(2, 28) < (2, 29)``
    is True.
    """
    return as_of.year - date_of_birth.year - (
        (as_of.month, as_of.day) < (date_of_birth.month, date_of_birth.day)
    )
