"""Swipe hot path.

Design goals: a swipe must cost only Redis round-trips (sub-millisecond each),
never a synchronous Postgres write. Matching is O(1) via reciprocal-like sets.

Per swipe:
  1. One Redis pipeline: rate-limit counter, dedup SADD into sw:{me},
     and (for likes) SADD into lk:{me} + SISMEMBER lk:{target} me.
  2. Append the row to an in-process buffer; a background task flushes
     batches to Postgres with COPY (write-behind).
  3. Mutual like -> create the match row in Postgres (rare event, ~1-5% of
     swipes) and push a real-time event to both users via the hub.
"""

import asyncio
import logging
import time
from datetime import datetime, timezone

from fastapi import HTTPException

from .. import cache, db
from ..config import settings
from ..ws import hub

log = logging.getLogger("swipes")


class SwipeBuffer:
    """Write-behind buffer: batches swipe rows into Postgres COPY calls."""

    def __init__(self) -> None:
        self._rows: list[tuple[int, int, bool, datetime]] = []
        self._task: asyncio.Task | None = None
        self._wake = asyncio.Event()

    def add(self, swiper_id: int, target_id: int, liked: bool) -> None:
        self._rows.append(
            (swiper_id, target_id, liked, datetime.now(timezone.utc))
        )
        if len(self._rows) >= settings.swipe_flush_max:
            self._wake.set()

    async def _flush(self) -> None:
        if not self._rows:
            return
        rows, self._rows = self._rows, []
        try:
            async with db.pool.acquire() as conn:
                # COPY into a temp table then upsert, so replayed/duplicate
                # swipes (e.g. after an instance restart) can't fail the batch.
                async with conn.transaction():
                    await conn.execute(
                        "CREATE TEMP TABLE _swipes_in "
                        "(LIKE swipes INCLUDING DEFAULTS) ON COMMIT DROP"
                    )
                    await conn.copy_records_to_table(
                        "_swipes_in",
                        records=rows,
                        columns=["swiper_id", "target_id", "liked", "created_at"],
                    )
                    await conn.execute(
                        "INSERT INTO swipes (swiper_id, target_id, liked, created_at) "
                        "SELECT swiper_id, target_id, liked, created_at FROM _swipes_in "
                        "ON CONFLICT (swiper_id, target_id) DO NOTHING"
                    )
        except Exception:
            # Put rows back so they are retried on the next tick.
            self._rows = rows + self._rows
            log.exception("swipe flush failed; %d rows requeued", len(rows))

    async def _run(self) -> None:
        while True:
            try:
                await asyncio.wait_for(
                    self._wake.wait(), timeout=settings.swipe_flush_interval
                )
            except asyncio.TimeoutError:
                pass
            self._wake.clear()
            await self._flush()

    def start(self) -> None:
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        await self._flush()  # drain on shutdown


buffer = SwipeBuffer()


async def _rate_limit(user_id: int) -> None:
    now_sec = int(time.time())
    key = f"rl:sw:{user_id}:{now_sec}"
    pipe = cache.redis.pipeline()
    pipe.incr(key)
    pipe.expire(key, 2)
    count, _ = await pipe.execute()
    if count > settings.swipe_rate_limit:
        raise HTTPException(status_code=429, detail="Slow down")


async def _create_match(me: int, target: int) -> dict:
    a, b = (me, target) if me < target else (target, me)
    async with db.pool.acquire() as conn:
        row = await conn.fetchrow(
            "INSERT INTO matches (user_a, user_b) VALUES ($1, $2) "
            "ON CONFLICT (user_a, user_b) DO NOTHING "
            "RETURNING id, created_at",
            a,
            b,
        )
        if row is None:  # concurrent duplicate — fetch the winner
            row = await conn.fetchrow(
                "SELECT id, created_at FROM matches WHERE user_a=$1 AND user_b=$2",
                a,
                b,
            )
    return {"id": row["id"], "created_at": row["created_at"].isoformat()}


# Atomic dedup + like + reciprocal check in ONE Redis round trip.
# Returns {added, mutual}. Duplicate swipes never mutate the like set,
# so a recorded "pass" can't silently turn into a "like" on a retry.
_SWIPE_LUA = """
local added = redis.call('SADD', KEYS[1], ARGV[1])
local mutual = 0
if ARGV[2] == '1' then
  if added == 1 then redis.call('SADD', KEYS[2], ARGV[1]) end
  mutual = redis.call('SISMEMBER', KEYS[3], ARGV[3])
end
return {added, mutual}
"""
_swipe_script = None


async def swipe(me: int, target_id: int, liked: bool) -> dict:
    global _swipe_script
    if target_id == me:
        raise HTTPException(status_code=400, detail="Cannot swipe yourself")
    await _rate_limit(me)

    if _swipe_script is None:
        _swipe_script = cache.redis.register_script(_SWIPE_LUA)
    added, mutual = await _swipe_script(
        keys=[
            cache.swiped_key(me),
            cache.likes_key(me),
            cache.likes_key(target_id),
        ],
        args=[target_id, "1" if liked else "0", me],
    )

    if added == 0:
        # Already swiped this person: idempotent no-op (client retries,
        # double taps). Report current match state, create nothing.
        return {"matched": bool(liked and mutual), "duplicate": True, "match": None}

    buffer.add(me, target_id, liked)

    if liked and mutual:
        match = await _create_match(me, target_id)
        # Tell both users right away; include each side's counterpart profile.
        profiles = await cache.redis.hgetall(cache.profile_key(me))
        target_profile = await cache.redis.hgetall(cache.profile_key(target_id))
        await hub.publish(
            [target_id],
            {"type": "match", "match_id": match["id"], "with": profiles},
        )
        await hub.publish(
            [me],
            {"type": "match", "match_id": match["id"], "with": target_profile},
        )
        return {"matched": True, "duplicate": False, "match": match}

    return {"matched": False, "duplicate": False, "match": None}
