"""Recommendation feed.

Serving a swipe deck must be fast, so decks are precomputed into a Redis list
(feed:{user}) and GET /api/recommendations is normally a single LPOP.

When the feed runs dry we generate more candidates:
  1. GEOSEARCH around the user (Redis geo index, sorted by distance).
  2. Batch-filter out already-swiped ids with SMISMEMBER (one round trip).
  3. Apply gender/age preferences against the Redis profile cache.
  4. Serve the first page, push the surplus into feed:{user} with a TTL.

Postgres is only touched on a cold fallback (sparse areas / new regions).
"""

import random
from datetime import date, datetime

from .. import cache, db
from ..config import settings


def _age(birthdate_str: str) -> int:
    b = datetime.strptime(birthdate_str, "%Y-%m-%d").date()
    today = date.today()
    return today.year - b.year - ((today.month, today.day) < (b.month, b.day))


def _wants(pref_gender: str, gender: str) -> bool:
    return pref_gender == "everyone" or pref_gender == gender


def _card(profile: dict, distance_km: float | None) -> dict:
    return {
        "id": int(profile["id"]),
        "name": profile["name"],
        "age": _age(profile["birthdate"]),
        "gender": profile["gender"],
        "bio": profile["bio"],
        "photo_url": profile["photo_url"],
        "distance_km": round(distance_km, 1) if distance_km is not None else None,
    }


async def _geo_candidates(me: dict, exclude: set[int]) -> list[tuple[int, float]]:
    """Nearby user ids (with distance km), nearest first, minus exclusions."""
    try:
        found = await cache.redis.geosearch(
            cache.GEO_KEY,
            member=str(me["id"]),
            radius=me["pref_radius_km"] or settings.rec_search_radius_km,
            unit="km",
            sort="ASC",
            count=settings.rec_candidate_batch,
            withdist=True,
        )
    except Exception:
        return []  # user not in geo index yet
    out = []
    for member, dist in found:
        uid = int(member)
        if uid != me["id"] and uid not in exclude:
            out.append((uid, float(dist)))
    return out


async def _filter_swiped(me_id: int, ids: list[int]) -> list[int]:
    if not ids:
        return []
    flags = await cache.redis.smismember(cache.swiped_key(me_id), ids)
    return [uid for uid, seen in zip(ids, flags) if not seen]


async def _profiles(ids: list[int]) -> dict[int, dict]:
    if not ids:
        return {}
    pipe = cache.redis.pipeline()
    for uid in ids:
        pipe.hgetall(cache.profile_key(uid))
    results = await pipe.execute()
    found = {uid: p for uid, p in zip(ids, results) if p}

    missing = [uid for uid in ids if uid not in found]
    if missing:  # cache miss -> hydrate from Postgres and repopulate
        rows = await db.pool.fetch(
            "SELECT id, name, birthdate, gender, bio, photo_url FROM users "
            "WHERE id = ANY($1)",
            missing,
        )
        for row in rows:
            user = dict(row)
            await cache.put_profile(user)
            found[user["id"]] = cache.cache_profile_mapping(user)
    return found


async def _cold_fallback(me: dict, exclude: set[int], limit: int) -> list[dict]:
    """No geo candidates (new region, sparse area): pull from Postgres."""
    rows = await db.pool.fetch(
        "SELECT u.id, u.name, u.birthdate, u.gender, u.bio, u.photo_url "
        "FROM users u "
        "WHERE u.id <> $1 AND NOT EXISTS "
        "  (SELECT 1 FROM swipes s WHERE s.swiper_id = $1 AND s.target_id = u.id) "
        "ORDER BY u.id DESC LIMIT $2",
        me["id"],
        limit * 3,
    )
    # Recent swipes may still be in the write-behind buffer, not yet in
    # Postgres — Redis is the source of truth for "already swiped".
    ok_ids = set(await _filter_swiped(me["id"], [r["id"] for r in rows]))
    cards = []
    for row in rows:
        if row["id"] in exclude or row["id"] not in ok_ids:
            continue
        profile = cache.cache_profile_mapping(dict(row))
        age = _age(profile["birthdate"])
        if not _wants(me["pref_gender"], profile["gender"]):
            continue
        if not (me["pref_min_age"] <= age <= me["pref_max_age"]):
            continue
        cards.append(_card(profile, None))
    random.shuffle(cards)
    return cards[:limit]


async def get_recommendations(me: dict, limit: int = 10) -> list[dict]:
    feed = cache.feed_key(me["id"])
    popped = await cache.redis.lpop(feed, limit) or []
    cards: list[dict] = []

    ids = [int(x) for x in popped]
    ids = await _filter_swiped(me["id"], ids)  # feed may predate recent swipes
    profiles = await _profiles(ids)
    dists = await _distances(me["id"], ids)
    cards += [_card(profiles[uid], dists.get(uid)) for uid in ids if uid in profiles]

    if len(cards) >= limit:
        return cards[:limit]

    # Feed exhausted: generate a new batch.
    exclude = {c["id"] for c in cards}
    candidates = await _geo_candidates(me, exclude)
    cand_ids = await _filter_swiped(me["id"], [uid for uid, _ in candidates])
    dist_by_id = dict(candidates)
    profiles = await _profiles(cand_ids)

    fresh: list[dict] = []
    for uid in cand_ids:
        p = profiles.get(uid)
        if not p:
            continue
        age = _age(p["birthdate"])
        if not _wants(me["pref_gender"], p["gender"]):
            continue
        if not (me["pref_min_age"] <= age <= me["pref_max_age"]):
            continue
        fresh.append(_card(p, dist_by_id.get(uid)))

    need = limit - len(cards)
    cards += fresh[:need]
    surplus = fresh[need:]
    if surplus:
        pipe = cache.redis.pipeline()
        pipe.rpush(feed, *[c["id"] for c in surplus])
        pipe.expire(feed, settings.rec_feed_ttl_seconds)
        await pipe.execute()

    if len(cards) < limit:
        cards += await _cold_fallback(
            me, {c["id"] for c in cards}, limit - len(cards)
        )
    return cards


async def _distances(me_id: int, ids: list[int]) -> dict[int, float]:
    if not ids:
        return {}
    pipe = cache.redis.pipeline()
    for uid in ids:
        pipe.geodist(cache.GEO_KEY, str(me_id), str(uid), unit="km")
    results = await pipe.execute()
    return {uid: float(d) for uid, d in zip(ids, results) if d is not None}
