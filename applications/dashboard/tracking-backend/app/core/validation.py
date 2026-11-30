"""Shared RequestValidationError handler.

Starlette/FastAPI echo the offending request value back in each error's
``input`` field. A literal ``NaN`` / ``Infinity`` in a JSON body parses to a
non-finite float, which ``JSONResponse`` (``allow_nan=False``) refuses to
serialise, turning a plain 422 into an HTTP 500. This handler renders the
standard 422 body but converts non-finite floats to strings first. All other
validation errors are rendered exactly as FastAPI's default handler does.
"""

from __future__ import annotations

import math
from typing import Any

from fastapi import Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


def sanitize_non_finite(value: Any) -> Any:
    """Recursively replace NaN / +-Infinity floats with their string names."""
    if isinstance(value, float) and not math.isfinite(value):
        if math.isnan(value):
            return "NaN"
        return "Infinity" if value > 0 else "-Infinity"
    if isinstance(value, dict):
        return {k: sanitize_non_finite(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [sanitize_non_finite(v) for v in value]
    return value


async def request_validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = sanitize_non_finite(jsonable_encoder(exc.errors()))
    return JSONResponse(status_code=422, content={"detail": errors})
