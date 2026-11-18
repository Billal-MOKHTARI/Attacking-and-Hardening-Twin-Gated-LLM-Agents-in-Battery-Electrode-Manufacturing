"""WebSocket hub with channels and per-client throttling (Section 18).

Channels: `testbed` (sandbox and live testbed state), `runs/<id>` (one experiment or run),
`events` (global events: experiments, jobs, providers). Simulation code runs in worker threads
and publishes through `hub.publish`, which is thread safe.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from ..core.hashing import dumps

log = logging.getLogger("elas.ws")

THROTTLED_TYPES = {"process", "testbed_state"}


@dataclass(eq=False)  # identity equality and hashing: clients live in a set
class Client:
    ws: WebSocket
    channel: str
    queue: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(maxsize=500))
    max_hz: float = 5.0
    last_sent: dict[str, float] = field(default_factory=dict)


class Hub:
    def __init__(self) -> None:
        self.clients: set[Client] = set()
        self.loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop

    def subscribers(self, channel: str) -> int:
        return sum(1 for c in self.clients if c.channel == channel)

    def publish(self, channel: str, message: dict[str, Any]) -> None:
        """Thread-safe publish. Drops throttled message types above the client's rate."""
        if self.loop is None or not self.clients:
            return
        try:
            self.loop.call_soon_threadsafe(self._fanout, channel, message)
        except RuntimeError:  # loop closed during shutdown
            pass

    def _fanout(self, channel: str, message: dict[str, Any]) -> None:
        mtype = message.get("type", "")
        now = time.monotonic()
        payload = None
        for c in list(self.clients):
            if c.channel != channel and not (channel.startswith("runs/") and c.channel == "runs/*"):
                continue
            if mtype in THROTTLED_TYPES:
                last = c.last_sent.get(mtype, 0.0)
                if now - last < 1.0 / max(0.5, c.max_hz):
                    continue
                c.last_sent[mtype] = now
            if payload is None:
                payload = dumps(message)
            try:
                c.queue.put_nowait(payload)
            except asyncio.QueueFull:
                # Slow client: drop the oldest message so that state stays current.
                try:
                    c.queue.get_nowait()
                    c.queue.put_nowait(payload)
                except Exception:
                    pass

    async def serve(self, ws: WebSocket, channel: str) -> None:
        await ws.accept()
        client = Client(ws=ws, channel=channel)
        try:
            hz = float(ws.query_params.get("hz", "5"))
            client.max_hz = min(5.0, max(0.5, hz))
        except ValueError:
            pass
        self.clients.add(client)
        sender = asyncio.create_task(self._sender(client))
        try:
            while True:
                msg = await ws.receive_text()
                try:
                    data = json.loads(msg)
                except json.JSONDecodeError:
                    continue
                if data.get("type") == "ping":
                    await client.queue.put(json.dumps({"type": "pong", "t": time.time()}))
        except WebSocketDisconnect:
            pass
        except Exception as exc:  # pragma: no cover
            log.debug("websocket closed: %s", exc)
        finally:
            sender.cancel()
            self.clients.discard(client)

    async def _sender(self, client: Client) -> None:
        try:
            while True:
                payload = await client.queue.get()
                await client.ws.send_text(payload)
        except Exception:
            pass


hub = Hub()


def _token_ok(ws: WebSocket) -> bool:
    from ..app import SESSION_TOKEN, allowed_hosts
    if ws.headers.get("host", "") not in allowed_hosts():
        return False
    return ws.query_params.get("token") == SESSION_TOKEN


def register_ws(app: FastAPI) -> None:
    @app.websocket("/ws/testbed")
    async def ws_testbed(ws: WebSocket):
        if not _token_ok(ws):
            await ws.close(code=4403)
            return
        await hub.serve(ws, "testbed")

    @app.websocket("/ws/events")
    async def ws_events(ws: WebSocket):
        if not _token_ok(ws):
            await ws.close(code=4403)
            return
        await hub.serve(ws, "events")

    @app.websocket("/ws/runs/{run_id}")
    async def ws_runs(ws: WebSocket, run_id: str):
        if not _token_ok(ws):
            await ws.close(code=4403)
            return
        await hub.serve(ws, f"runs/{run_id}")
