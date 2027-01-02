"""Opt-in chart preferences and read-only exchange announcements."""
import asyncio
import json
import re
import time
from urllib.parse import urlsplit

from aiohttp import web


def validate(data):
    def require(ok):
        if not ok:
            raise web.HTTPBadRequest(text="Invalid chart settings")

    def label(s):
        return isinstance(s, str) and 0 < len(s.strip()) <= 32

    def coin(s):
        return isinstance(s, str) and re.fullmatch("[A-Z0-9]{2,15}", s)

    require(isinstance(data, dict) and set(data) == {"folders", "layouts"})
    for key in data:
        require(isinstance(data[key], list) and len(data[key]) <= 12)
        names = set()
        for row in data[key]:
            require(isinstance(row, dict) and label(row.get("name")) and row["name"] not in names)
            names.add(row["name"])
            if key == "folders":
                require(set(row) == {"name", "coins"} and isinstance(row["coins"], list))
                require(len(row["coins"]) <= 40 and all(coin(c) for c in row["coins"]))
                continue
            require(set(row) == {"name", "n", "panes", "split", "sync"})
            require(type(row["n"]) is int and row["n"] in (1, 2, 4))
            require(type(row["split"]) is int and 32 <= row["split"] <= 68)
            require(isinstance(row["sync"], list) and len(row["sync"]) <= 4)
            require(all(k in ("time", "cursor", "coin", "interval") for k in row["sync"]))
            require(isinstance(row["panes"], list) and len(row["panes"]) == 4)
            for p in row["panes"]:
                require(isinstance(p, dict) and set(p) == {"coin", "market", "interval"})
                require(coin(p["coin"]) and p["market"] in ("spot", "futures"))
                require(p["interval"] in ("1m", "5m", "15m", "1h", "4h", "1d"))
    return data


async def preferences(users, uid, body=None):
    if body is not None:
        rev = body.get("revision")
        if type(rev) is not int or not 0 <= rev < 2**53:
            raise web.HTTPBadRequest()
        payload = json.dumps(validate(body.get("data")), ensure_ascii=False)
        if rev == 0:
            rows = await users._q("INSERT INTO chart_desks(user_id, revision, payload) VALUES (?, 1, ?) "
                                  "ON CONFLICT(user_id) DO NOTHING RETURNING revision", (uid, payload), True)
        else:
            rows = await users._q("UPDATE chart_desks SET payload=?, revision=revision+1 "
                                  "WHERE user_id=? AND revision=? RETURNING revision", (payload, uid, rev), True)
        if not rows:
            raise web.HTTPConflict(text="Reload your saved layouts first")
        return {"revision": rows[0][0]}
    rows = await users._q("SELECT revision,payload FROM chart_desks WHERE user_id=?", (uid,), True)
    return {"revision": rows[0][0], "data": json.loads(rows[0][1])} if rows else {"revision": 0, "data": None}


def headlines(items):
    out = []
    for item in items:
        url = item.get("url", "")
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.netloc not in ("announcements.bybit.com", "www.bybit.com"):
            continue
        if item.get("title") and isinstance(item.get("publishTime"), int):
            out.append({"title": item["title"][:240], "url": url, "time": item["publishTime"]})
    return sorted(out, key=lambda x: x["time"], reverse=True)[:12]


class Listings:
    def __init__(self):
        self.lock = asyncio.Lock()
        self.next = 0
        self.value = {"items": [], "asof": 0, "stale": True}

    async def read(self, session):
        async with self.lock:
            if time.monotonic() < self.next:
                return self.value
            try:
                async with session.get("https://api.bybit.com/v5/announcements/index",
                                       params={"locale": "en-US", "type": "new_crypto", "limit": 12},
                                       timeout=5, allow_redirects=False) as r:
                    r.raise_for_status()
                    data = await r.json()
                    if data["retCode"] != 0:
                        raise ValueError("Unavailable")
                    items = headlines(data["result"]["list"])
                    self.value = {"items": items, "asof": int(time.time()*1000), "stale": False}
            except Exception:
                self.value = {**self.value, "stale": True}
            self.next = time.monotonic() + (60 if self.value["stale"] else 300)
            return self.value
