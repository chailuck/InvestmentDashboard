"""Shared FastAPI dependencies for the financial-plan routers.

Every route depends on ``get_current_user_id`` (Bearer JWT, any role).
Handlers stay thin: parse -> call a service -> return a schema. No business
logic and no direct DB access lives in the routers.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user_id
from app.core.config import get_settings
from app.database.session import get_db
from app.services.financial_plan.ownership import parse_user_id
from app.services.financial_plan.rate_limit import enforce_rate_limit


async def _current_user(user_id: Annotated[str, Depends(get_current_user_id)]) -> uuid.UUID:
    return parse_user_id(user_id)


UserId = Annotated[uuid.UUID, Depends(_current_user)]
DB = Annotated[AsyncSession, Depends(get_db)]


def rate_limited(bucket: str, setting_name: str) -> Callable[..., Awaitable[None]]:
    """Per-user Redis rate limit; the limit is read from settings at call time."""

    async def _dependency(user_id: UserId) -> None:
        await enforce_rate_limit(str(user_id), bucket, getattr(get_settings(), setting_name))

    return _dependency
