"""Redis layer: every swipe-path read/write goes through here.

Key layout (all O(1) or O(log N) operations):
  sw:{user}    SET   ids this user has already swiped (dedup + feed filter)
  lk:{user}    SET   ids this user has liked (reciprocal-like match check)
  geo:users    GEO   lng/lat of every active user (candidate search)
  prof:{user}  HASH  cached public profile card (avoids Postgres on rec path)
  feed:{user}  LIST  precomputed recommendation queue
  rl:sw:{user}:{sec} STRING  per-second swipe rate limit counter
  pub/sub channel "events": fan-out of match/message events across instances
"""

import redis.asyncio as aioredis

from .config import settings

redis: aioredis.Redis = None  # type: ignore[assignment]

EVENTS_CHANNEL = "events"


def swiped_key(user_id: int) -> str:
    return f"sw:{user_id}"


def likes_key(user_id: int) -> str:
    return f"lk:{user_id}"


def profile_key(user_id: int) -> str:
    return f"prof:{user_id}"


def feed_key(user_id: int) -> str:
    return f"feed:{user_id}"


GEO_KEY = "geo:users"


async def connect() -> aioredis.Redis:
    global redis
    redis = aioredis.from_url(
        settings.redis_url, encoding="utf-8", decode_responses=True
    )
    await redis.ping()
    return redis


async def disconnect() -> None:
    global redis
    if redis is not None:
        await redis.aclose()
        redis = None  # type: ignore[assignment]


def cache_profile_mapping(user: dict) -> dict:
    """Fields stored in the prof:{id} hash — the public swipe-card payload."""
    return {
        "id": str(user["id"]),
        "name": user["name"],
        "birthdate": str(user["birthdate"]),
        "gender": user["gender"],
        "bio": user["bio"] or "",
        "photo_url": user["photo_url"] or "",
    }


async def put_profile(user: dict) -> None:
    await redis.hset(profile_key(user["id"]), mapping=cache_profile_mapping(user))


async def put_location(user_id: int, lng: float, lat: float) -> None:
    await redis.geoadd(GEO_KEY, (lng, lat, str(user_id)))
