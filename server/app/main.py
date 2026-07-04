import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import cache, db
from .auth import ws_user_id
from .config import settings
from .routers import auth, avatar, matches, profiles, recs, swipes
from .services.swipes import buffer as swipe_buffer
from .ws import hub

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db.connect()
    await cache.connect()
    hub.start()
    swipe_buffer.start()
    yield
    await swipe_buffer.stop()  # drains pending swipes to Postgres
    await hub.stop()
    await cache.disconnect()
    await db.disconnect()


app = FastAPI(title="Ember — dating app API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(profiles.router)
app.include_router(recs.router)
app.include_router(swipes.router)
app.include_router(matches.router)
app.include_router(avatar.router)


@app.get("/healthz")
async def healthz():
    await cache.redis.ping()
    await db.pool.fetchval("SELECT 1")
    return {"ok": True}


@app.websocket("/ws")
async def ws_endpoint(websocket: WebSocket):
    user_id = await ws_user_id(websocket)
    if user_id is None:
        await websocket.close(code=4401)
        return
    await websocket.accept()
    hub.connect(user_id, websocket)
    try:
        while True:
            # Client -> server traffic is just keepalive pings; all sends go
            # through the REST API so they are validated and persisted once.
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        hub.disconnect(user_id, websocket)


# Serve the built React app (web/dist) in production images.
_static_dir = os.path.abspath(
    os.environ.get(
        "STATIC_DIR",
        os.path.join(os.path.dirname(__file__), "..", "..", "web", "dist"),
    )
)
if settings.serve_static and os.path.isdir(_static_dir):
    app.mount(
        "/assets",
        StaticFiles(directory=os.path.join(_static_dir, "assets")),
        name="assets",
    )

    @app.get("/{path:path}")
    async def spa(path: str):
        candidate = os.path.normpath(os.path.join(_static_dir, path))
        if (
            path
            and candidate.startswith(_static_dir + os.sep)
            and os.path.isfile(candidate)
        ):
            return FileResponse(candidate)
        return FileResponse(os.path.join(_static_dir, "index.html"))
