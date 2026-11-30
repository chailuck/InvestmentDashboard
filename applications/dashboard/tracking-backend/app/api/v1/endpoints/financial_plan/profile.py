from __future__ import annotations

from fastapi import APIRouter

from app.schemas.financial_plan.profile import ProfileIn, ProfileOut
from app.services.financial_plan import profile_service

from .deps import DB, UserId

router = APIRouter(tags=["Financial Plan - Profile"])


@router.get("/profile", response_model=ProfileOut)
async def get_profile(user_id: UserId, db: DB) -> ProfileOut:
    dob, age = await profile_service.get_profile(db, user_id)
    return ProfileOut(date_of_birth=dob, current_age=age)


@router.put("/profile", response_model=ProfileOut)
async def put_profile(body: ProfileIn, user_id: UserId, db: DB) -> ProfileOut:
    dob, age = await profile_service.put_profile(db, user_id, body.date_of_birth)
    return ProfileOut(date_of_birth=dob, current_age=age)
