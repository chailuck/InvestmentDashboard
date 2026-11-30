"""The ONLY module of the financial-plan feature that reads ``ft_*`` tables.

Live values reuse the tracking Dashboard's own helpers
(``get_balance_grid`` + ``current_value_by_item``) so "latest balance" has the
exact same meaning as on the Dashboard (the most recent populated
quarter-slot). The grid is computed at most once per distinct tracking set
per resolver instance (= per request).

Security: every ft_* query carries an explicit ``user_id == caller`` filter on
the set and the item; nothing relies on a join alone.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.category import Category
from app.models.fp_plan_item import FpPlanItem
from app.models.sub_category import SubCategory
from app.models.tracking_item import TrackingItem
from app.models.tracking_set import TrackingSet
from app.services.dashboard_balance_grid import CurrentValue, current_value_by_item, get_balance_grid

from .common import slot_label


@dataclass(frozen=True)
class ResolvedValue:
    amount: Decimal
    as_of: str | None
    source: str  # manual | live | frozen | cache
    link_broken: bool
    no_data: bool  # linked, not frozen, but tracking has no populated slot


@dataclass(frozen=True)
class LiveItem:
    tracking_item_id: uuid.UUID
    value: Decimal
    as_of: str
    type_id: uuid.UUID


class LiveValueResolver:
    """Request-scoped, memoised access to the latest tracked balances."""

    def __init__(self, db: AsyncSession, user_id: uuid.UUID) -> None:
        self._db = db
        self._user_id = user_id
        self._by_set: dict[uuid.UUID, dict[uuid.UUID, CurrentValue | None]] = {}

    async def _set_values(self, set_id: uuid.UUID) -> dict[uuid.UUID, CurrentValue | None]:
        cached = self._by_set.get(set_id)
        if cached is None:
            grid = await get_balance_grid(self._db, tracking_set_id=set_id)
            cached = current_value_by_item(grid)
            self._by_set[set_id] = cached
        return cached

    async def live_items(self, tracking_item_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, LiveItem]:
        """Latest balance per tracking item (only items WITH data, owned by the
        caller). Items of foreign users / missing items are simply absent."""
        ids = set(tracking_item_ids)
        if not ids:
            return {}
        rows = (
            await self._db.execute(
                select(TrackingItem.id, TrackingItem.type_id, Category.tracking_set_id)
                .join(SubCategory, SubCategory.id == TrackingItem.sub_category_id)
                .join(Category, Category.id == SubCategory.category_id)
                .join(TrackingSet, TrackingSet.id == Category.tracking_set_id)
                .where(
                    TrackingItem.id.in_(ids),
                    TrackingItem.user_id == self._user_id,
                    TrackingSet.user_id == self._user_id,
                )
            )
        ).all()
        out: dict[uuid.UUID, LiveItem] = {}
        for item_id, type_id, set_id in rows:
            current = (await self._set_values(set_id)).get(item_id)
            if current is not None:
                out[item_id] = LiveItem(
                    tracking_item_id=item_id,
                    value=current.value,
                    as_of=slot_label(current.year, current.quarter),
                    type_id=type_id,
                )
        return out

    async def set_items(self, set_id: uuid.UUID) -> list[tuple[TrackingItem, LiveItem | None]]:
        """Every tracking item of ``set_id`` (caller-owned) with its latest
        value, in hierarchy order. The caller must have verified the set."""
        items = list(
            (
                await self._db.execute(
                    select(TrackingItem)
                    .join(SubCategory, SubCategory.id == TrackingItem.sub_category_id)
                    .join(Category, Category.id == SubCategory.category_id)
                    .where(
                        Category.tracking_set_id == set_id,
                        TrackingItem.user_id == self._user_id,
                        Category.user_id == self._user_id,
                    )
                    .order_by(Category.order_index, SubCategory.order_index, TrackingItem.order_index, TrackingItem.id)
                )
            ).scalars()
        )
        values = await self._set_values(set_id)
        out: list[tuple[TrackingItem, LiveItem | None]] = []
        for item in items:
            cur = values.get(item.id)
            live = (
                LiveItem(item.id, cur.value, slot_label(cur.year, cur.quarter), item.type_id)
                if cur is not None
                else None
            )
            out.append((item, live))
        return out

    async def resolve_items(self, items: Iterable[FpPlanItem]) -> dict[uuid.UUID, ResolvedValue]:
        items = list(items)
        needs_live = {
            i.tracking_item_id
            for i in items
            if i.source == "tracking" and not i.is_frozen and i.tracking_item_id is not None
        }
        live = await self.live_items(needs_live)
        return {i.id: resolve_value(i, live.get(i.tracking_item_id) if i.tracking_item_id else None) for i in items}


def resolve_value(item: FpPlanItem, live: LiveItem | None) -> ResolvedValue:
    """Pure value-resolution rule (design 2.5): manual | frozen | live | cache."""
    if item.source != "tracking":
        return ResolvedValue(item.amount, None, "manual", False, False)
    broken = item.tracking_item_id is None
    if item.is_frozen:
        return ResolvedValue(item.amount, item.frozen_as_of, "frozen", broken, False)
    if live is not None:
        return ResolvedValue(live.value, live.as_of, "live", False, False)
    cached = item.live_cache_amount
    return ResolvedValue(
        cached if cached is not None else Decimal(0),
        item.live_cache_as_of if cached is not None else None,
        "cache",
        broken,
        not broken,
    )
