from __future__ import annotations

from datetime import date

from .base import FpRequest, FpResponse


class ProfileIn(FpRequest):
    date_of_birth: date | None = None


class ProfileOut(FpResponse):
    date_of_birth: date | None = None
    current_age: int | None = None
