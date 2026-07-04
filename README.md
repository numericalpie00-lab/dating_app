# 🔥 Ember — a Tinder-style dating app

Full-stack dating app: swipe deck with drag gestures, O(1) real-time
matching, and live chat — built to keep the swipe/match hot path off the
database entirely.

**Stack:** FastAPI (Python, async) · Redis (hot path: dedup, matching, geo,
feeds, pub/sub) · PostgreSQL (durable: users, swipes, matches, messages) ·
React + Vite · WebSockets · Docker Compose

See [ARCHITECTURE.md](ARCHITECTURE.md) for the design and how it scales to
Tinder-size traffic.

## Measured performance

On a 4-core dev container running the load generator, 4 API workers, Redis
**and** Postgres together (`server/loadtest/swipe_bench.py`, 10,000 unique
swipes across 200 users):

```
throughput : 1,163 swipes/s (single box, client on-box)
latency ms : p50=17.1  p90=30.5  p99=53.5   (end-to-end HTTP)
errors     : 0        matches created: 314
```

A single uncontended swipe costs ~1–2 ms server-side: one atomic Redis Lua
round trip (dedup + like + reciprocal match check), with Postgres writes
batched behind the response. API instances are stateless — throughput scales
horizontally.

## Quick start (Docker)

```bash
docker compose up --build -d
docker compose run --rm seed        # 200 demo users around San Francisco
open http://localhost:8000
```

Log in as **demo@ember.app / password123** (every seeded user's password is
`password123`), swipe with drag or the ✕/♥ buttons, match, chat.
Set `JWT_SECRET` in the environment for anything non-local.

## Local development

Prereqs: Python 3.11+, Node 20+, PostgreSQL, Redis.

```bash
# services (or point DATABASE_URL/REDIS_URL wherever you like)
redis-server --daemonize yes
sudo -u postgres psql -c "CREATE ROLE dating LOGIN PASSWORD 'dating' CREATEDB;" \
                       -c "CREATE DATABASE dating OWNER dating;"

# backend — http://localhost:8000 (schema migrates on startup)
cd server
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m app.seed 200
.venv/bin/python -m uvicorn app.main:app --reload --port 8000

# frontend dev server — http://localhost:5173 (proxies /api and /ws)
cd ../web
npm install
npm run dev
```

Tests (end-to-end against a scratch database + Redis DB 15):

```bash
cd server && .venv/bin/python -m pytest tests/ -q
```

Load test:

```bash
.venv/bin/python -m uvicorn app.main:app --port 8000 --workers 4
.venv/bin/python loadtest/swipe_bench.py --users 200 --swipes 10000 \
    --concurrency 24 --procs 3
```

## API surface

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/auth/signup` | create account (18+, validated) → JWT |
| POST | `/api/auth/login` | log in → JWT |
| GET/PATCH | `/api/me` | read/update profile, prefs, location |
| GET | `/api/recommendations` | next swipe-deck page (precomputed feed) |
| POST | `/api/swipes` | swipe `{target_id, liked}` → `{matched, match}` |
| GET | `/api/matches` | matches with last-message preview |
| GET/POST | `/api/matches/{id}/messages` | chat history (keyset paging) / send |
| WS | `/ws?token=` | live `match` and `message` events |
| GET | `/healthz` | Redis + Postgres health |

## Repo layout

```
server/
  app/                 FastAPI app
    services/swipes.py   swipe hot path: Lua match check + write-behind batcher
    services/recs.py     geo candidate generation + feed queues
    ws.py                WebSocket hub bridged by Redis pub/sub
    routers/             auth, profiles, recommendations, swipes, matches, avatar
    seed.py              demo data
  tests/               end-to-end API + WebSocket tests (pytest)
  loadtest/            multi-process swipe benchmark
web/                   React SPA (Vite): deck, match modal, matches, chat, profile
Dockerfile             multi-stage: SPA build → Python image serving API + static
docker-compose.yml     postgres + redis + api (+ seed tool)
```
