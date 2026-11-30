"""Plan assets & liabilities: CRUD, tracking-set import, freeze / unfreeze and
the live-value cache refresh.

Tracking items are READ-ONLY inputs: nothing here writes an ``ft_*`` row and
deleting a plan item never deletes the tracking item.
"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.models.fp_plan import FpPlan
from app.models.fp_plan_item import FpPlanItem
from app.models.fp_plan_item_type_rule import FpPlanItemTypeRule
from app.schemas.financial_plan.plan_item import (
    ImportTrackingSetIn,
    ItemTypeBrief,
    PlanItemInput,
    PlanItemOut,
)
from app.services.item_type_capabilities import Capability
from app.services.item_type_registry import ItemTypeRegistry

from .asset_resolver import LiveValueResolver, ResolvedValue
from .common import commit_or_conflict, count_where
from .errors import bad_request, conflict
from .ownership import get_item_or_404, get_item_type_or_404, get_plan_or_404, get_tracking_set_or_404

_log = get_logger("fp.items")


async def load_rules(db: AsyncSession, plan: FpPlan) -> dict[uuid.UUID, bool]:
    rows = await db.execute(
        select(FpPlanItemTypeRule.item_type_id, FpPlanItemTypeRule.included).where(
            FpPlanItemTypeRule.plan_id == plan.id, FpPlanItemTypeRule.user_id == plan.user_id
        )
    )
    return {r.item_type_id: r.included for r in rows}


def effective_included(item: FpPlanItem, rules: dict[uuid.UUID, bool]) -> bool:
    """``include_override`` wins; else the type rule; default included (no
    type, or a type with no rule row)."""
    if item.include_override is not None:
        return item.include_override
    if item.item_type_id is not None and item.item_type_id in rules:
        return rules[item.item_type_id]
    return True


def to_out(
    item: FpPlanItem,
    resolved: ResolvedValue,
    rules: dict[uuid.UUID, bool],
    type_labels: dict[uuid.UUID, str],
) -> PlanItemOut:
    type_id = item.item_type_id
    return PlanItemOut(
        id=item.id,
        plan_id=item.plan_id,
        kind=item.kind,
        name=item.name,
        source=item.source,
        tracking_item_id=item.tracking_item_id,
        item_type_id=type_id,
        item_type=ItemTypeBrief(id=type_id, label=type_labels[type_id])
        if type_id is not None and type_id in type_labels
        else None,
        amount=item.amount,
        is_frozen=item.is_frozen,
        frozen_as_of=item.frozen_as_of,
        return_rate=item.return_rate,
        interest_rate=item.interest_rate,
        monthly_payment=item.monthly_payment,
        remaining_term_months=item.remaining_term_months,
        is_liquid=item.is_liquid,
        withdrawal_priority=item.withdrawal_priority,
        include_override=item.include_override,
        order_index=item.order_index,
        effective_amount=resolved.amount,
        as_of=resolved.as_of,
        value_source=resolved.source,  # type: ignore[arg-type]
        link_broken=resolved.link_broken,
        included=effective_included(item, rules),
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


async def _type_labels(db: AsyncSession) -> dict[uuid.UUID, str]:
    registry = await ItemTypeRegistry.create(db)
    return {rt.id: rt.label for rt in registry.all_ordered()}


async def _outs(db: AsyncSession, plan: FpPlan, items: list[FpPlanItem], resolver: LiveValueResolver) -> list[PlanItemOut]:
    resolved = await resolver.resolve_items(items)
    rules = await load_rules(db, plan)
    labels = await _type_labels(db)
    return [to_out(i, resolved[i.id], rules, labels) for i in items]


async def fetch_items(db: AsyncSession, plan: FpPlan) -> list[FpPlanItem]:
    return list(
        (
            await db.execute(
                select(FpPlanItem)
                .where(FpPlanItem.plan_id == plan.id, FpPlanItem.user_id == plan.user_id)
                .order_by(FpPlanItem.order_index.asc(), FpPlanItem.created_at.asc(), FpPlanItem.id.asc())
            )
        ).scalars()
    )


async def list_items(db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID) -> list[PlanItemOut]:
    plan = await get_plan_or_404(db, plan_id, user_id)
    items = await fetch_items(db, plan)
    return await _outs(db, plan, items, LiveValueResolver(db, user_id))


async def _single_out(db: AsyncSession, plan: FpPlan, item: FpPlanItem) -> PlanItemOut:
    return (await _outs(db, plan, [item], LiveValueResolver(db, plan.user_id)))[0]


async def _next_order(db: AsyncSession, plan: FpPlan) -> int:
    current = (
        await db.execute(select(func.max(FpPlanItem.order_index)).where(FpPlanItem.plan_id == plan.id))
    ).scalar_one_or_none()
    return 0 if current is None else int(current) + 1


async def _check_cap(db: AsyncSession, plan: FpPlan, adding: int = 1) -> None:
    current = await count_where(db, FpPlanItem, FpPlanItem.plan_id == plan.id)
    if current + adding > get_settings().fp_max_items_per_plan:
        raise conflict("Plan item limit reached")


def _apply_editable(item: FpPlanItem, data: PlanItemInput, *, include_amount: bool) -> None:
    item.name = data.name
    if include_amount:
        item.amount = data.amount
    item.return_rate = data.return_rate
    item.interest_rate = data.interest_rate
    item.monthly_payment = data.monthly_payment
    item.remaining_term_months = data.remaining_term_months
    item.is_liquid = data.is_liquid
    item.withdrawal_priority = data.withdrawal_priority
    item.item_type_id = data.item_type_id
    item.include_override = data.include_override


async def create_item(db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID, data: PlanItemInput) -> PlanItemOut:
    # Row lock serialises concurrent creates so the cap check cannot be raced.
    plan = await get_plan_or_404(db, plan_id, user_id, for_update=True)
    await _check_cap(db, plan)
    if data.item_type_id is not None:
        await get_item_type_or_404(db, data.item_type_id)
    item = FpPlanItem(
        user_id=user_id,
        plan_id=plan.id,
        kind=data.kind,
        source="manual",
        order_index=await _next_order(db, plan),
    )
    _apply_editable(item, data, include_amount=True)
    db.add(item)
    await commit_or_conflict(db, "Plan item conflicts with an existing one")
    await db.refresh(item)
    _log.info("fp plan item created", plan_id=str(plan.id), item_id=str(item.id), kind=item.kind)
    return await _single_out(db, plan, item)


async def update_item(
    db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID, item_id: uuid.UUID, data: PlanItemInput
) -> PlanItemOut:
    plan = await get_plan_or_404(db, plan_id, user_id)
    item = await get_item_or_404(db, item_id, plan)
    if data.kind != item.kind:
        raise bad_request("kind cannot be changed")
    if data.item_type_id is not None:
        await get_item_type_or_404(db, data.item_type_id)
    # Source / tracking link are immutable; a tracking row's amount is owned by
    # the tracker (live) or by freeze (snapshot), never by a manual edit.
    _apply_editable(item, data, include_amount=item.source == "manual")
    await commit_or_conflict(db, "Plan item conflicts with an existing one")
    await db.refresh(item)
    _log.info("fp plan item updated", plan_id=str(plan.id), item_id=str(item.id))
    return await _single_out(db, plan, item)


async def delete_item(db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID, item_id: uuid.UUID) -> None:
    plan = await get_plan_or_404(db, plan_id, user_id)
    item = await get_item_or_404(db, item_id, plan)
    await db.delete(item)  # plan row only - never the tracking item
    await db.commit()
    _log.info("fp plan item deleted", plan_id=str(plan.id), item_id=str(item_id))


# ── tracking import ─────────────────────────────────────────────────────────


async def import_tracking_set(
    db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID, data: ImportTrackingSetIn
) -> tuple[int, int, list[PlanItemOut]]:
    plan = await get_plan_or_404(db, plan_id, user_id, for_update=True)
    await get_tracking_set_or_404(db, data.tracking_set_id, user_id)

    resolver = LiveValueResolver(db, user_id)
    candidates = await resolver.set_items(data.tracking_set_id)
    registry = await ItemTypeRegistry.create(db)

    existing = set(
        (
            await db.execute(
                select(FpPlanItem.tracking_item_id).where(
                    FpPlanItem.plan_id == plan.id, FpPlanItem.tracking_item_id.is_not(None)
                )
            )
        ).scalars()
    )
    to_create = []
    skipped = 0
    for tracking_item, live in candidates:
        if live is None:  # no populated balance anywhere -> nothing to import
            skipped += 1
            continue
        if tracking_item.id in existing:
            if data.skip_existing:
                skipped += 1
                continue
            raise conflict("A tracking item from this set is already linked in this plan")
        to_create.append((tracking_item, live))

    await _check_cap(db, plan, adding=len(to_create))  # all-or-nothing

    order = await _next_order(db, plan)
    frozen = data.mode == "frozen"
    created: list[FpPlanItem] = []
    for tracking_item, live in to_create:
        rt = registry.get(tracking_item.type_id)
        is_property = rt is not None and rt.has_capability(Capability.COUNTS_AS_PROPERTY.value)
        row = FpPlanItem(
            user_id=user_id,
            plan_id=plan.id,
            kind="asset",
            name=tracking_item.name,
            source="tracking",
            tracking_item_id=tracking_item.id,
            item_type_id=tracking_item.type_id,
            amount=live.value,
            is_frozen=frozen,
            frozen_as_of=live.as_of if frozen else None,
            live_cache_amount=live.value,
            live_cache_as_of=live.as_of,
            is_liquid=not is_property,
            include_override=False if tracking_item.exclusive else None,
            order_index=order,
        )
        order += 1
        db.add(row)
        created.append(row)
    plan.tracking_set_id = data.tracking_set_id
    await commit_or_conflict(db, "A tracking item from this set is already linked in this plan")
    for row in created:
        await db.refresh(row)
    outs = await _outs(db, plan, created, resolver) if created else []
    _log.info("fp tracking set imported", plan_id=str(plan.id), created=len(created), skipped=skipped, mode=data.mode)
    return len(created), skipped, outs


# ── freeze / unfreeze / refresh ─────────────────────────────────────────────


async def freeze_item(db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID, item_id: uuid.UUID) -> PlanItemOut:
    plan = await get_plan_or_404(db, plan_id, user_id)
    item = await get_item_or_404(db, item_id, plan)
    if item.source != "tracking":
        raise bad_request("Only tracking-linked items can be frozen")
    if not item.is_frozen:
        live = (await LiveValueResolver(db, user_id).live_items([item.tracking_item_id])).get(item.tracking_item_id) if item.tracking_item_id else None
        if live is not None:
            item.amount, item.frozen_as_of = live.value, live.as_of
        elif item.live_cache_amount is not None:
            item.amount, item.frozen_as_of = item.live_cache_amount, item.live_cache_as_of
        else:
            raise conflict("No live or cached value is available to freeze")
        item.is_frozen = True
        await commit_or_conflict(db, "Plan item conflicts with an existing one")
        await db.refresh(item)
        _log.info("fp plan item frozen", plan_id=str(plan.id), item_id=str(item.id))
    return await _single_out(db, plan, item)


async def unfreeze_item(db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID, item_id: uuid.UUID) -> PlanItemOut:
    plan = await get_plan_or_404(db, plan_id, user_id)
    item = await get_item_or_404(db, item_id, plan)
    if item.source != "tracking":
        raise bad_request("Only tracking-linked items can be unfrozen")
    if item.tracking_item_id is None:
        raise conflict("The link to the tracking item is broken; cannot return to live values")
    if item.is_frozen:
        item.is_frozen = False
        item.frozen_as_of = None
        await commit_or_conflict(db, "Plan item conflicts with an existing one")
        await db.refresh(item)
        _log.info("fp plan item unfrozen", plan_id=str(plan.id), item_id=str(item.id))
    return await _single_out(db, plan, item)


async def refresh_live_cache(db: AsyncSession, plan: FpPlan, resolver: LiveValueResolver | None = None) -> int:
    """Write the latest live balance (and the tracking item's type) into the
    plan items' cache. A single UPDATE per changed row; unchanged rows are not
    touched. Idempotent. Returns the number of updated rows."""
    items = [
        i
        for i in await fetch_items(db, plan)
        if i.source == "tracking" and i.tracking_item_id is not None
    ]
    if not items:
        return 0
    resolver = resolver or LiveValueResolver(db, plan.user_id)
    live = await resolver.live_items({i.tracking_item_id for i in items})  # type: ignore[misc]
    updated = 0
    for item in items:
        current = live.get(item.tracking_item_id)  # type: ignore[arg-type]
        if current is None:
            continue
        changed = False
        if item.live_cache_amount != current.value or item.live_cache_as_of != current.as_of:
            item.live_cache_amount, item.live_cache_as_of = current.value, current.as_of
            changed = True
        if item.item_type_id != current.type_id:
            item.item_type_id = current.type_id
            changed = True
        if changed:
            updated += 1
    if updated:
        await db.commit()
    return updated


async def refresh_items(db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID) -> int:
    plan = await get_plan_or_404(db, plan_id, user_id)
    updated = await refresh_live_cache(db, plan)
    _log.info("fp live cache refreshed", plan_id=str(plan.id), updated=updated)
    return updated

