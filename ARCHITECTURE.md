# Ember — Architecture

A Tinder-style dating app designed so the two hot paths — **swiping** and
**match detection** — stay low-latency at high active-user counts, while
everything durable lives in a relational store.

```
                    ┌─────────────────────────────┐
  React SPA ──────► │  FastAPI instances (async)  │ ◄── WebSocket (matches/chat)
  (swipe deck)      │  stateless, N replicas      │
                    └──────┬───────────────┬──────┘
                           │               │
                 hot path  │               │  durable path
                           ▼               ▼
                    ┌────────────┐   ┌────────────┐
                    │   Redis    │   │  Postgres  │
                    │ swipe sets │   │ users      │
                    │ like sets  │   │ swipes  ◄──┼── write-behind batches (COPY)
                    │ geo index  │   │ matches    │
                    │ feed queues│   │ messages   │
                    │ pub/sub    │   └────────────┘
                    └────────────┘
```

## The swipe hot path

A swipe is the most frequent operation in the system (Tinder: ~1.6B/day,
~20k/s average, several × that at peak). The rule here: **a swipe never
waits on Postgres.**

`POST /api/swipes` costs:

1. **One Redis round trip** — a Lua script that atomically:
   - `SADD sw:{me} target` → dedup (idempotent retries, double-taps)
   - `SADD lk:{me} target` (only for likes, only if not a duplicate —
     a recorded "pass" can never silently become a "like")
   - `SISMEMBER lk:{target} me` → reciprocal-like check, **O(1) matching**
2. **An in-process buffer append** — the durable swipe row is flushed to
   Postgres in the background (`COPY` into a temp table + upsert) every
   250 ms or 500 rows, whichever comes first. Buffers drain on shutdown;
   the `ON CONFLICT DO NOTHING` upsert makes replays harmless.
3. Only on a mutual like (~1–5 % of swipes) does the request touch
   Postgres synchronously, inserting the match row
   (`user_a < user_b` + unique constraint = a pair can match exactly once,
   even under concurrent reciprocal swipes), then fans out a real-time
   event over Redis pub/sub.

Measured on this repo's dev container (4 shared cores running client,
4 uvicorn workers, Redis *and* Postgres): **~1,160 swipes/s sustained,
p50 17 ms / p99 54 ms end-to-end over HTTP, 0 errors** — while the
server-side cost of a single uncontended swipe is ~1–2 ms. On real
hardware with the load generator off-box, each API instance goes much
further, and instances are stateless so you add replicas linearly.

**Trade-off, stated explicitly:** the write-behind buffer means a crashed
instance can lose up to ~250 ms of swipe rows in Postgres. Redis still has
them (dedup and matching stay correct — users never re-see a card); only the
analytical/durable copy lags. For a dating app this is the right trade; if
you want zero loss, swap the in-process buffer for a Redis Stream consumed
by a flusher, at the cost of one more network hop per swipe.

## Match detection

Classic approaches scan a `likes` table on every swipe. Here, matching is a
set-membership check that rides along in the same Redis script as the swipe
write — O(1), no extra round trip, atomic with the like registration, so two
users liking each other simultaneously still produce exactly one match (the
Postgres unique constraint is the final arbiter).

## Recommendations (the deck)

Serving a deck must feel instant, so decks are **precomputed**:

- `GET /api/recommendations` is normally one `LPOP feed:{user} n`.
- On feed miss: `GEOSEARCH` on the Redis geo index (nearest-first) →
  `SMISMEMBER sw:{user}` batch-filters everyone already swiped → gender/age
  preferences applied against Redis profile hashes → first page returned,
  surplus pushed back into `feed:{user}` with a TTL.
- Postgres is touched only on a cold fallback (sparse regions), and profile
  hashes self-heal from Postgres on cache miss.
- Location changes invalidate the feed.

Swap-in point for something smarter (ELO/embedding ranking, ML scoring): the
feed generator is one function; the serving path (LPOP) doesn't change.

## Real-time (matches + chat)

Each API instance keeps local WebSocket connections and subscribes to a
Redis pub/sub channel. Events (`match`, `message`) are published addressed
to user ids; every instance forwards to whichever recipients are connected
locally. Instances stay stateless — a user can be connected to any replica,
and REST writes on one replica reach sockets on another.

Messages themselves are written synchronously to Postgres (chat volume is
tiny next to swipes) and delivered optimistically over pub/sub.

## Data model (Postgres)

- `users` — profile, prefs, bcrypt password hash, lat/lng
- `swipes(swiper_id, target_id, liked)` — PK on the pair; written by batcher
- `matches(user_a < user_b, unique)` — one row per pair, checked constraint
- `messages(match_id, sender_id, body)` — indexed `(match_id, id DESC)` for
  keyset pagination (`?before_id=`)

## Scaling this to Tinder size

What's here runs one Redis and one Postgres. The seams for the next 100× are
already in the key/schema design:

| Concern | Now | At scale |
|---|---|---|
| API | N uvicorn workers | same containers behind an LB/ASG; nothing sticky except WS (any replica is fine thanks to pub/sub) |
| Redis capacity | 1 node | Redis Cluster. All hot keys (`sw:`, `lk:`, `feed:`, `prof:`) are per-user and shard naturally. The swipe script touches two users' keys → in cluster mode run it as two steps (dedup+like on `{me}` slot, `SISMEMBER` on `{target}` slot) or use hash tags per region |
| Geo index | one `geo:users` zset | geoshard: one geo key per S2/geohash cell (`geo:{cell}`), query the user's cell + neighbors — this is essentially Tinder's published geosharding design |
| Swipes table | single table | hash-partition by `swiper_id`; archive cold partitions to object storage; it's append-only and never read on the hot path |
| Messages | single table | partition by `match_id`; or move to Cassandra/Scylla-style wide rows if chat volume demands |
| Pub/sub | Redis pub/sub | Redis Cluster pub/sub is fine to ~100k conns/instance; beyond that, NATS or sharded channels (`events:{user_id % N}`) |
| Media | generated SVG avatars | user photos → S3 + CDN, API stores URLs only (upload via presigned POST) |
| Likes-set growth | unbounded sets | TTL + periodic compaction: `lk:` entries only matter until matched or expired; `sw:` can expire after N months to re-surface old profiles (product choice) |
| Rate limiting | per-user INCR/EXPIRE | same keys work in cluster mode unchanged |

### Capacity sketch

Rough numbers for a Tinder-like load (75M MAU, ~20k swipes/s average,
60k/s peak):

- **API**: at ~2 ms CPU per swipe, one 8-core instance ≈ 3–4k swipes/s →
  ~20 instances at peak, plus headroom → an autoscaled fleet of 30–40.
- **Redis**: 60k ops/s is trivial for a cluster (single node does >100k);
  memory is the real dimension — ~1 KB per active user of sets/hashes →
  ~10M hot users ≈ 10–20 GB → a small cluster, sharded per-user.
- **Postgres**: the batcher turns 60k swipe rows/s into a few hundred COPY
  statements/s. Partitioned tables + one replica pair per shard region.

## Security notes

- bcrypt password hashing, JWT (HS256) bearer auth, 7-day expiry
- All match/message routes verify membership server-side
- Per-user swipe rate limit (25/s default) at the edge of the hot path
- Age ≥ 18 enforced at signup; payload validation via Pydantic throughout
- Secrets via env (`JWT_SECRET`); dev defaults are dev-only
