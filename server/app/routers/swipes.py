from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from ..auth import current_user_id
from ..services import swipes as swipe_service

router = APIRouter(prefix="/api", tags=["swipes"])


class SwipeIn(BaseModel):
    target_id: int = Field(gt=0)
    liked: bool


@router.post("/swipes")
async def create_swipe(body: SwipeIn, user_id: int = Depends(current_user_id)):
    return await swipe_service.swipe(user_id, body.target_id, body.liked)
