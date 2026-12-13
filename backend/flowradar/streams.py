"""Resilient Binance combined-stream WebSocket connection.

Respects Binance limits:
  * streams per connection are capped by the caller (we use 100, Binance allows up to 1024 on spot)
  * at most ~4 control messages per second (Binance limit is 5 incoming msgs/s incl. pong)
  * reconnect with backoff, and rotate before the 24h forced disconnect
"""
from __future__ import annotations

import asyncio
import logging
import random
import time
from typing import Awaitable, Callable, Iterable

import aiohttp

from .util import dumps, loads

log = logging.getLogger("flowradar.ws")

Handler = Callable[[str, dict], None]
ConnectHook = Callable[[], Awaitable[None] | None]

ROTATE_AFTER_SEC = 23 * 3600
CONTROL_MSG_INTERVAL = 0.25  # 4 msgs/s max


class StreamClient:
    def __init__(
        self,
        session: aiohttp.ClientSession,
        base_ws: str,
        streams: Iterable[str],
        handler: Handler,
        name: str,
        on_connect: ConnectHook | None = None,
    ) -> None:
        self.session = session
        self.base_ws = base_ws.rstrip("/")
        self.streams: set[str] = set(streams)
        self.handler = handler
        self.name = name
        self.on_connect = on_connect
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()
        self._control_q: asyncio.Queue[dict] = asyncio.Queue()
        self._req_id = 0
        self.connected = False
        self.messages = 0
        self.last_message_at = 0.0
        self.reconnects = 0

    # ---------- public ----------
    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name=f"ws:{self.name}")

    async def stop(self) -> None:
        self._stop.set()
        if self._ws is not None:
            await self._ws.close()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass

    def subscribe(self, streams: Iterable[str]) -> None:
        new = [s for s in streams if s not in self.streams]
        if not new:
            return
        self.streams.update(new)
        if self.connected:
            self._enqueue("SUBSCRIBE", new)

    def unsubscribe(self, streams: Iterable[str]) -> None:
        old = [s for s in streams if s in self.streams]
        if not old:
            return
        self.streams.difference_update(old)
        if self.connected:
            self._enqueue("UNSUBSCRIBE", old)

    def stats(self) -> dict:
        return {
            "name": self.name,
            "connected": self.connected,
            "streams": len(self.streams),
            "messages": self.messages,
            "reconnects": self.reconnects,
            "last_message_age_sec": round(time.time() - self.last_message_at, 1) if self.last_message_at else None,
        }

    # ---------- internals ----------
    def _enqueue(self, method: str, streams: list[str]) -> None:
        for i in range(0, len(streams), 50):
            self._req_id += 1
            self._control_q.put_nowait({"method": method, "params": streams[i : i + 50], "id": self._req_id})

    def _url(self) -> str:
        if not self.streams:
            return f"{self.base_ws}/stream"
        return f"{self.base_ws}/stream?streams={'/'.join(sorted(self.streams))}"

    async def _control_sender(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        while True:
            msg = await self._control_q.get()
            await ws.send_str(dumps(msg))
            await asyncio.sleep(CONTROL_MSG_INTERVAL)

    async def _run(self) -> None:
        backoff = 1.0
        while not self._stop.is_set():
            started = time.time()
            sender: asyncio.Task | None = None
            try:
                # drop stale control messages: the URL already contains the current stream set
                while not self._control_q.empty():
                    self._control_q.get_nowait()
                url = self._url()
                log.info("[%s] connecting (%d streams)", self.name, len(self.streams))
                async with self.session.ws_connect(url, heartbeat=None, autoping=True, max_msg_size=0, timeout=aiohttp.ClientWSTimeout(ws_close=10)) as ws:
                    self._ws = ws
                    self.connected = True
                    backoff = 1.0
                    sender = asyncio.create_task(self._control_sender(ws))
                    if self.on_connect:
                        res = self.on_connect()
                        if asyncio.iscoroutine(res):
                            await res
                    async for msg in ws:
                        if msg.type == aiohttp.WSMsgType.TEXT:
                            self.messages += 1
                            self.last_message_at = time.time()
                            data = loads(msg.data)
                            stream = data.get("stream")
                            if stream is None:
                                if "result" in data or "error" in data:
                                    if data.get("error"):
                                        log.error("[%s] control error: %s", self.name, data)
                                continue
                                # ignore other non-stream messages
                            payload = data.get("data")
                            if isinstance(payload, dict) and payload.get("e") == "serverShutdown":
                                log.warning("[%s] server shutdown notice, reconnecting", self.name)
                                break
                            try:
                                self.handler(stream, payload)
                            except Exception:  # never let one bad message kill the feed
                                log.exception("[%s] handler error on %s", self.name, stream)
                        elif msg.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                            break
                        if time.time() - started > ROTATE_AFTER_SEC:
                            log.info("[%s] rotating connection before 24h limit", self.name)
                            break
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.warning("[%s] connection error: %s", self.name, e)
            finally:
                self.connected = False
                self._ws = None
                if sender:
                    sender.cancel()
            if self._stop.is_set():
                break
            self.reconnects += 1
            sleep_for = backoff + random.uniform(0, 1)
            log.info("[%s] reconnecting in %.1fs", self.name, sleep_for)
            await asyncio.sleep(sleep_for)
            backoff = min(backoff * 2, 60)
