from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import Field, field_validator

from .base import FpRequest, FpResponse, Name, clean_name
from .overrides import Overrides


class ScenarioInput(FpRequest):
    name: Name
    description: Annotated[str, Field(max_length=5000)] | None = None
    overrides: Overrides

    _clean = field_validator("name")(clean_name)


class ScenarioOut(FpResponse):
    id: uuid.UUID
    plan_id: uuid.UUID
    name: str
    description: str | None
    overrides: dict[str, Any]
    has_missing_item_refs: bool = False
    created_at: datetime
    updated_at: datetime
