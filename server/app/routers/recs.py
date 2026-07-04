from fastapi import APIRouter, Depends, HTTPException, Query

from .. import db
from ..auth import current_user_id
from ..services.recs import get_recommendations

router = APIRouter(prefix="/api", tags=["recommendations"])


@router.get("/recommendations")
async def recommendations(
    user_id: int = Depends(current_user_id),
    limit: int = Query(default=10, ge=1, le=25),
):
    me = await db.pool.fetchrow(
        "SELECT id, pref_gender, pref_min_age, pref_max_age, pref_radius_km "
        "FROM users WHERE id=$1",
        user_id,
    )
    if me is None:
        raise HTTPException(status_code=404, detail="User not found")
    return {"profiles": await get_recommendations(dict(me), limit)}
