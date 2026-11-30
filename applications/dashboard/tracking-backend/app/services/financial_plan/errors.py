"""Domain errors for the Personal Financial Plan services.

They subclass ``HTTPException`` so they flow through FastAPI's normal error
path AND through the ``get_db`` dependency's rollback-on-exception handling
exactly like the repo's existing ``raise HTTPException(404, ...)`` pattern,
while keeping services free of status-code literals scattered in handlers.

Wire shape is the repo convention ``{"detail": "..."}``; engine precondition
failures use ``{"detail": {"code": "...", "message": "..."}}`` (HTTP 422).
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from app.engine import EngineError


class FpError(HTTPException):
    def __init__(self, status_code: int, detail: Any, headers: dict[str, str] | None = None) -> None:
        super().__init__(status_code=status_code, detail=detail, headers=headers)


def not_found(what: str) -> FpError:
    return FpError(404, f"{what} not found")


def conflict(message: str) -> FpError:
    return FpError(409, message)


def bad_request(message: str) -> FpError:
    return FpError(400, message)


def precondition_failed(code: str, message: str) -> FpError:
    return FpError(422, {"code": code, "message": message})


def from_engine_error(exc: EngineError) -> FpError:
    return precondition_failed(exc.code, exc.message)
