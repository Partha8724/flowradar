"""Opt-in, write-only event addresses. Never authorize actions from external messages."""
import re
import secrets
import time
from collections import deque

from aiohttp import web

NO_STORE = {"Cache-Control": "no-store"}


class AlertInbox:
    def __init__(self):
        self.boxes = {}

    def purge(self):
        now = time.time()
        self.boxes = {k: v for k, v in self.boxes.items() if v["until"] > now}

    def control(self, access, action):
        if not access.has("data") or not access.license_id:
            return web.json_response({"error": "A current subscription or trial is required."}, status=402)
        now = int(time.time())
        key = access.license_id
        box = self.boxes.get(key)
        if box and box["until"] <= now:
            self.boxes.pop(key)
            box = None
        if action == "remove":
            self.boxes.pop(key, None)
            box = None
        elif action == "start" and not box:
            self.purge()
            if len(self.boxes) >= 2000:
                return web.json_response({"error": "Inbox capacity reached."}, status=503)
            box = {"address": secrets.token_urlsafe(24), "until": min(now + 86400, access.exp),
                   "events": deque(maxlen=40)}
            self.boxes[key] = box
        elif action not in ("start", "read"):
            return web.json_response({"error": "Unknown action."}, status=400)
        return web.json_response({"address": box["address"], "until": box["until"],
                                  "events": list(box["events"])} if box else {"events": []}, headers=NO_STORE)

    def receive(self, address, body, snapshot):
        now = time.time()
        box = next((v for v in self.boxes.values() if v["address"] == address and v["until"] > now), None)
        if not box:
            return web.Response(status=404)
        if not isinstance(body, dict) or set(body) != {"symbol"} or not isinstance(body["symbol"], str):
            return web.Response(status=400)
        symbol = body["symbol"].upper().removesuffix(".P")
        if not re.fullmatch(r"[A-Z0-9]{2,15}USDT", symbol):
            return web.Response(status=400)
        events = box["events"]
        if events and int(now*1000) - events[0]["time"] < 1000:
            return web.Response(status=429)
        data = snapshot(symbol)
        events.appendleft({"symbol": symbol, "time": int(now*1000), "price": data.get("price"),
                           "market": data.get("market"), "signal": data.get("signal")})
        return web.Response(status=202)
