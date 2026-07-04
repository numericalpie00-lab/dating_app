from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import cache, db
from ..auth import current_user_id
from .auth import PREFS, public_user

router = APIRouter(prefix="/api", tags=["profiles"])


class ProfilePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    bio: str | None = Field(default=None, max_length=500)
    pref_gender: str | None = None
    pref_min_age: int | None = Field(default=None, ge=18, le=99)
    pref_max_age: int | None = Field(default=None, ge=18, le=99)
    pref_radius_km: int | None = Field(default=None, ge=1, le=500)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)


@router.get("/me")
async def get_me(user_id: int = Depends(current_user_id)):
    row = await db.pool.fetchrow("SELECT * FROM users WHERE id=$1", user_id)
    if row is None:
        raise HTTPException(status_code=404, detail="User not found")
    return public_user(row)


@router.patch("/me")
async def patch_me(body: ProfilePatch, user_id: int = Depends(current_user_id)):
    if body.pref_gender is not None and body.pref_gender not in PREFS:
        raise HTTPException(status_code=422, detail="Invalid pref_gender")

    fields = body.model_dump(exclude_none=True)
    if not fields:
        return await get_me(user_id)

    sets = ", ".join(f"{k}=${i+2}" for i, k in enumerate(fields))
    row = await db.pool.fetchrow(
        f"UPDATE users SET {sets} WHERE id=$1 RETURNING *",
        user_id,
        *fields.values(),
    )
    await cache.put_profile(dict(row))
    if row["lat"] is not None and row["lng"] is not None:
        await cache.put_location(user_id, row["lng"], row["lat"])
        # Location changed: the precomputed deck may be stale.
        if "lat" in fields or "lng" in fields:
            await cache.redis.delete(cache.feed_key(user_id))
    return public_user(row)
