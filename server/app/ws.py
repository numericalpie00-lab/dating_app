"""Real-time delivery: per-instance WebSocket hub bridged by Redis pub/sub.

Any API instance can publish an event (new match, new message) addressed to
user ids; every instance receives it on the "events" channel and forwards it
to whichever of those users are connected locally. This keeps instances
stateless and lets WebSocket traffic scale horizontally.
"""

import asyncio
import json
import logging

from fastapi import WebSocket

from . import cache

log = logging.getLogger("ws")


class Hub:
    def __init__(self) -> None:
        self._sockets: dict[int, set[WebSocket]] = {}
        self._listener: asyncio.Task | None = None

    def connect(self, user_id: int, ws: WebSocket) -> None:
        self._sockets.setdefault(user_id, set()).add(ws)

    def disconnect(self, user_id: int, ws: WebSocket) -> None:
        conns = self._sockets.get(user_id)
        if conns:
            conns.discard(ws)
            if not conns:
                self._sockets.pop(user_id, None)

    async def publish(self, user_ids: list[int], event: dict) -> None:
        """Publish an event to users, wherever they are connected."""
        await cache.redis.publish(
            cache.EVENTS_CHANNEL, json.dumps({"to": user_ids, "event": event})
        )

    async def _deliver_local(self, user_ids: list[int], event: dict) -> None:
        payload = json.dumps(event)
        for uid in user_ids:
            for ws in list(self._sockets.get(uid, ())):
                try:
                    await ws.send_text(payload)
                except Exception:
                    self.disconnect(uid, ws)

    async def _listen(self) -> None:
        pubsub = cache.redis.pubsub()
        await pubsub.subscribe(cache.EVENTS_CHANNEL)
        try:
            async for msg in pubsub.listen():
                if msg["type"] != "message":
                    continue
                try:
                    data = json.loads(msg["data"])
                    await self._deliver_local(data["to"], data["event"])
                except Exception:
                    log.exception("bad event payload")
        finally:
            await pubsub.aclose()

    def start(self) -> None:
        self._listener = asyncio.create_task(self._listen())

    async def stop(self) -> None:
        if self._listener:
            self._listener.cancel()
            try:
                await self._listener
            except asyncio.CancelledError:
                pass
            self._listener = None


hub = Hub()
