---
name: verify
description: Build, launch, and drive the Ember dating app end-to-end (FastAPI + Redis + Postgres backend, React SPA) to verify changes at the browser surface.
---

# Verifying the Ember dating app

## Build & launch

```bash
# one-time: services + role/db (idempotent)
pg_ctlcluster 16 main start || true
redis-server --daemonize yes --save '' --appendonly no || true
sudo -u postgres psql -c "CREATE ROLE dating LOGIN PASSWORD 'dating' CREATEDB;" \
                       -c "CREATE DATABASE dating OWNER dating;" 2>/dev/null || true

cd server
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m app.seed 200          # demo@ember.app / password123
(cd ../web && npm install && npm run build)   # SPA served by the API
.venv/bin/python -m uvicorn app.main:app --port 8000 &
curl -s localhost:8000/healthz            # {"ok":true}
```

Backend integration tests (separate scratch DB, safe to run anytime):
`cd server && .venv/bin/python -m pytest tests/ -q`

## Drive the UI (Playwright)

Global playwright at `/opt/node22/lib/node_modules/playwright/index.mjs`
(import by absolute path in an .mjs script; `chromium.launch()` finds the
preinstalled browser). Flows worth driving:

1. Login `demo@ember.app` / `password123` → `.card` renders.
2. Drag-swipe: `mouse.down` at card center, move ±250px x, `mouse.up`.
   Top card is the **last** `.card` element (stack renders reversed).
3. Match: sign up a fresh user at lat 37.7749 / lng -122.4194 via the API,
   have them POST a like on Demo, then `PATCH /api/me` (any lat/lng) as Demo
   to invalidate the precomputed feed — the fresh user (0 km away) surfaces
   near the top of the next deck refill. Click `.like-btn` → `.match-modal`.
4. Chat both directions with two `browser.newPage()` pages (separate
   contexts = separate logins); live delivery arrives via WebSocket.

## Gotchas

- Demo's rec feed is a precomputed Redis list (`feed:{id}`); new users won't
  surface until it drains or is invalidated by a location PATCH.
- Seeded users all have password `password123`; emails are `{name}{i}@example.com`.
- Wipe state: `redis-cli flushdb` + drop/recreate the `dating` database, reseed.
