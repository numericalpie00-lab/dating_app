"""End-to-end fixtures: boot a real uvicorn server against a scratch
database (dating_test) and Redis DB 15, both wiped per session."""

import os
import socket
import subprocess
import sys
import time
import urllib.request

import pytest

SERVER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PG_ADMIN_URL = os.environ.get(
    "TEST_PG_ADMIN_URL", "postgresql://dating:dating@localhost:5432/postgres"
)
TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://dating:dating@localhost:5432/dating_test"
)
TEST_REDIS_URL = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/15")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _reset_databases() -> None:
    import asyncio

    import asyncpg
    import redis as redis_sync

    async def reset_pg():
        conn = await asyncpg.connect(PG_ADMIN_URL)
        await conn.execute("DROP DATABASE IF EXISTS dating_test (FORCE)")
        await conn.execute("CREATE DATABASE dating_test")
        await conn.close()

    asyncio.run(reset_pg())
    r = redis_sync.from_url(TEST_REDIS_URL)
    r.flushdb()
    r.close()


@pytest.fixture(scope="session")
def server():
    _reset_databases()
    port = _free_port()
    env = {
        **os.environ,
        "DATABASE_URL": TEST_DB_URL,
        "REDIS_URL": TEST_REDIS_URL,
        "JWT_SECRET": "test-secret",
        "SERVE_STATIC": "0",
        "SWIPE_FLUSH_INTERVAL": "0.05",
        "SWIPE_RATE_LIMIT": "10000",
    }
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app",
         "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
        cwd=SERVER_DIR,
        env=env,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        deadline = time.time() + 30
        while True:
            try:
                with urllib.request.urlopen(base + "/healthz", timeout=1):
                    break
            except Exception:
                if proc.poll() is not None:
                    raise RuntimeError("server exited during startup")
                if time.time() > deadline:
                    raise TimeoutError("server did not become healthy")
                time.sleep(0.2)
        yield base
    finally:
        proc.terminate()
        proc.wait(timeout=10)
