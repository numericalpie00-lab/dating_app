"""Postgres access layer: connection pool + idempotent schema migration.

Postgres is the durable system of record. The swipe hot path never blocks on
it (see services/swipes.py); everything else (profiles, matches, messages)
uses it directly since those operations are orders of magnitude rarer than
swipes.
"""

import asyncpg

from .config import settings

pool: asyncpg.Pool | None = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    name          TEXT NOT NULL,
    birthdate     DATE NOT NULL,
    gender        TEXT NOT NULL,            -- 'woman' | 'man' | 'nonbinary'
    pref_gender   TEXT NOT NULL DEFAULT 'everyone',
    pref_min_age  INT  NOT NULL DEFAULT 18,
    pref_max_age  INT  NOT NULL DEFAULT 99,
    pref_radius_km INT NOT NULL DEFAULT 100,
    bio           TEXT NOT NULL DEFAULT '',
    photo_url     TEXT NOT NULL DEFAULT '',
    lat           DOUBLE PRECISION,
    lng           DOUBLE PRECISION,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- One row per (swiper, target). Written by the write-behind batcher.
-- At Tinder scale this table is hash-partitioned by swiper_id and old rows
-- are archived; see ARCHITECTURE.md.
CREATE TABLE IF NOT EXISTS swipes (
    swiper_id  BIGINT NOT NULL,
    target_id  BIGINT NOT NULL,
    liked      BOOLEAN NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (swiper_id, target_id)
);

-- user_a < user_b is enforced so a pair can only match once.
CREATE TABLE IF NOT EXISTS matches (
    id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_a     BIGINT NOT NULL REFERENCES users(id),
    user_b     BIGINT NOT NULL REFERENCES users(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT matches_ordered CHECK (user_a < user_b),
    CONSTRAINT matches_unique UNIQUE (user_a, user_b)
);
CREATE INDEX IF NOT EXISTS matches_user_a_idx ON matches (user_a);
CREATE INDEX IF NOT EXISTS matches_user_b_idx ON matches (user_b);

CREATE TABLE IF NOT EXISTS messages (
    id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    match_id   BIGINT NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    sender_id  BIGINT NOT NULL REFERENCES users(id),
    body       TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS messages_match_idx ON messages (match_id, id DESC);
"""


async def connect() -> asyncpg.Pool:
    global pool
    pool = await asyncpg.create_pool(
        settings.database_url, min_size=2, max_size=10, command_timeout=10
    )
    async with pool.acquire() as conn:
        await conn.execute(SCHEMA)
    return pool


async def disconnect() -> None:
    global pool
    if pool is not None:
        await pool.close()
        pool = None
