"""Telegram for every signed-in visitor: their own alerts and a daily summary, also while FlowRadar is closed.

- One bot (TELEGRAM_BOT_TOKEN, set by the owner). A visitor connects with a one-time link that lasts 10 minutes.
- The same alert rules as web/src/alertRules.ts, checked here every few seconds with the limits of the account's plan.
- A person who blocks the bot, sends /stop or deletes the account is forgotten straight away.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import secrets
import time
from typing import Any, Awaitable, Callable

import aiohttp

from .note import fmt_price, usd

log = logging.getLogger("flowradar.tg")

SITE = "https://flowradar.dpdns.org"
KINDS = ("above", "below", "move", "whale", "liq", "flow")
MOVE_MS = 15 * 60_000
COOLDOWN_MS = 15 * 60_000
EVENT_COOLDOWN_MS = 60_000  # whale / liquidation rules that repeat: at most one message a minute
MAX_RULES = 50
CODE_SEC = 600
SUMMARY_HOUR = 3  # 03:00 UTC = 8:30 in India
SYMBOL = re.compile(r"[A-Z0-9]{2,15}USDT")


def rule_limit(tier: str) -> int:
    return 5 if tier == "lite" else 20 if tier in ("pro", "trial", "owner") else 1


def _num(x: Any) -> float:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return 0.0
    return v if math.isfinite(v) else 0.0


def clean_rules(raw: Any, old: list[dict], now: int) -> list[dict]:
    """The rules a browser sent, checked field by field and joined with what the server knows about them.
    `seen` is the server's own clock, so a phone with a wrong clock can't fire on events from before the rule."""
    known = {r["id"]: r for r in old}
    out: list[dict] = []
    for r in raw if isinstance(raw, list) else []:
        if not isinstance(r, dict) or len(out) >= MAX_RULES:
            continue
        rid, kind, sym, value = str(r.get("id") or ""), r.get("kind"), str(r.get("symbol") or ""), _num(r.get("value"))
        if not re.fullmatch(r"[a-z0-9]{4,20}", rid) or kind not in KINDS or not SYMBOL.fullmatch(sym) or any(x["id"] == rid for x in out):
            continue
        if kind != "flow" and value <= 0:
            continue
        confirm = r.get("confirm", {})
        if not isinstance(confirm, dict) or any(key not in ("spike", "share", "whales") for key in confirm):
            continue
        confirm = {key: _num(v) for key, v in confirm.items()}
        if any(v <= 0 or v > (100 if key == "share" else 1e12) for key, v in confirm.items()):
            continue
        if r.get("pressure", "buy") not in ("buy", "sell"):
            continue
        k = known.get(rid)
        same = bool(k) and (k["kind"], k["symbol"], k["value"]) == (kind, sym, value)
        fired = max(min(int(_num(r.get("fired"))), now), int(k.get("fired") or 0) if k else 0)
        on, touched = bool(r.get("on")), int(_num(r.get("touched")))
        if on and same and not k["on"] and int(k.get("fired") or 0) > touched:
            on = False  # it fired here while that browser was not looking
        was_on = same and k["on"]
        out.append({"id": rid, "kind": kind, "symbol": sym, "value": value, "dir": r.get("dir") if r.get("dir") in ("up", "down") else "any",
                    "repeat": bool(r.get("repeat")), "on": on, "created": int(_num(r.get("created"))) or now,
                    "seen": k["seen"] if was_on else now, **({"fired": fired} if fired else {}),
                    **({"armed": True} if was_on and k.get("armed") else {})})
        if confirm:
            out[-1].update(confirm=confirm, pressure=r.get("pressure", "buy"))
    return out


def confirmed(rule, coin):
    filters = rule.get("confirm")
    if not filters:
        return True
    data = coin.get("confirm")
    if not data:
        return False
    share = data["buy"] if rule.get("pressure") != "sell" else 100 - data["buy"]
    return (share >= filters.get("share", 0) and data["spike"] >= filters.get("spike", 0)
            and data["whales"] >= filters.get("whales", 0))


def runnable(rules: list[dict], tier: str, paid: bool, free: list[str] | tuple[str, ...]) -> list[dict]:
    return sorted((r for r in rules if r["on"] and (paid or r["symbol"] in free)), key=lambda r: r["created"])[:rule_limit(tier)]


def _dir_ok(d: str, up: bool) -> bool:
    return d == "any" or (d == "up") == up


def describe(r: dict) -> str:
    c, d, v = r["symbol"].removesuffix("USDT"), r["dir"], r["value"]
    return {"above": lambda: f"{c} goes above {fmt_price(v)}", "below": lambda: f"{c} goes below {fmt_price(v)}",
            "move": lambda: f"{c} moves {'up or down' if d == 'any' else d} {v:g}% within 15 min",
            "whale": lambda: f"{c} whale {'buy' if d == 'up' else 'sell' if d == 'down' else 'trade'} of {usd(v)} or more",
            "liq": lambda: f"{c} {'shorts' if d == 'up' else 'longs' if d == 'down' else 'longs or shorts'} liquidated, {usd(v)} or more",
            "flow": lambda: f"{c} heavy {'buying' if d == 'up' else 'selling' if d == 'down' else 'buying or selling'} (5 min)"}[r["kind"]]()


def evaluate(rules: list[dict], feed: dict, state: dict, now: int) -> tuple[list[tuple[dict, str]], bool]:
    """Check rules against one feed. Changes the rules in place; returns (rule, message) pairs and "something to save".
    state = {"hist": {sym: [(ms, price)]}, "sig": {sym: signal}} as it was BEFORE this feed."""
    out: list[tuple[dict, str]] = []
    dirty = False
    for r in rules:
        c = feed["coins"].get(r["symbol"])
        if not r["on"] or not c:
            continue
        p, coin, fired, msg = c.get("price"), r["symbol"].removesuffix("USDT"), int(r.get("fired") or 0), None
        since = max(fired, r["seen"])
        if r["kind"] in ("above", "below"):
            if not p:
                continue
            waiting = p < r["value"] if r["kind"] == "above" else p > r["value"]
            if waiting and not r.get("armed"):
                r["armed"] = dirty = True  # saved, so a cross during a server restart is still told
            elif not waiting and r.get("armed"):
                r["armed"] = False
                msg = f"{'🟢' if r['kind'] == 'above' else '🔴'} {coin} is {r['kind']} {fmt_price(r['value'])}\nPrice now {fmt_price(p)}."
        elif r["kind"] == "move":
            h = [x for x in state["hist"].get(r["symbol"], []) if x[0] >= max(now - MOVE_MS, since)]
            if p and h and (not fired or now - fired >= COOLDOWN_MS):
                ch = (p / h[0][1] - 1) * 100
                if abs(ch) >= r["value"] and _dir_ok(r["dir"], ch > 0):
                    msg = f"{'🟢' if ch > 0 else '🔴'} {coin} {ch:+.2f}% in {max(1, round((now - h[0][0]) / 60_000))} min\nFrom {fmt_price(h[0][1])} to {fmt_price(p)}."
        elif r["kind"] in ("whale", "liq"):
            if fired and now - fired < EVENT_COOLDOWN_MS:
                continue
            whale = r["kind"] == "whale"
            up = "BUY" if whale else "SHORT"
            hits = [e for e in c["whales" if whale else "liqs"] if e["time"] > since and _num(e["usd"]) >= r["value"] and _dir_ok(r["dir"], e["side"] == up)]
            if hits:
                e = max(hits, key=lambda x: x["usd"])
                icon = "🟢" if e["side"] == up else "🔴"
                msg = (f"{icon} Whale {'bought' if e['side'] == 'BUY' else 'sold'} {usd(e['usd'])} of {coin}\nAt {fmt_price(e['price'])} on {'spot' if e.get('market') == 'spot' else 'futures'}."
                       if whale else f"{icon} {usd(e['usd'])} {coin} {e['side'].lower()} liquidated\nAt {fmt_price(e['price'])} on {e['venue']}.")
        elif c.get("signal"):
            before, sig = state["sig"].get(r["symbol"]), c["signal"]
            if before is not None and before != sig and sig in ("HEAVY_BUY", "HEAVY_SELL") and _dir_ok(r["dir"], sig == "HEAVY_BUY") and (not fired or now - fired >= COOLDOWN_MS):
                buy = sig == "HEAVY_BUY"
                msg = f"{'🟢' if buy else '🔴'} Heavy {'buying' if buy else 'selling'} on {coin}\nThe last 5 minutes of trades lean strongly to {'buyers' if buy else 'sellers'}. This shows what traders did, not what comes next."
        if msg and confirmed(r, c):
            if r.get("confirm"):
                msg += f" · 5m filters matched ({c['market']})"
            r["fired"], dirty = now, True
            if not r["repeat"]:
                r["on"] = False
            out.append((r, msg))
    return out, dirty


def remember(state: dict, feed: dict, now: int) -> None:
    """Add a feed to the memory; coins nobody asks about any more are dropped."""
    state["hist"] = {s: [x for x in state["hist"].get(s, []) if now - x[0] <= MOVE_MS] + ([(now, c["price"])] if c.get("price") else [])
                     for s, c in feed["coins"].items()}
    state["sig"] = {s: c.get("signal") or state["sig"].get(s) for s, c in feed["coins"].items() if c.get("signal") or state["sig"].get(s)}


def summary_text(note: dict, prices: list[str]) -> str | None:
    lines = prices + list(note.get("lines") or [])
    if not lines:
        return None
    return "☀️ FlowRadar daily summary\n\n" + "\n\n".join(f"• {x}" for x in lines[:10]) + "\n\nData, not advice. Stop this summary: /summary"


class TelegramAlerts:
    def __init__(self, session: aiohttp.ClientSession, token: str, users: Any, payments: Any,
                 feed: Callable[[list[str], int], Awaitable[dict]], note: Callable[[], Awaitable[tuple[dict, list[str]]]]) -> None:
        self.session, self.token, self.users, self.payments, self.feed, self.note = session, token.strip(), users, payments, feed, note
        self.bot = ""
        self.links: dict[str, dict] = {}  # user id -> {chat, rules, summary, made, license}
        self.codes: dict[str, tuple[str, float]] = {}
        self.state: dict = {"hist": {}, "sig": {}}
        self.last = 0
        self.q: asyncio.Queue[tuple[int, str, str]] = asyncio.Queue(maxsize=5000)
        self.enabled = bool(self.token and users.enabled)
        self._lock = asyncio.Lock()  # a slow read must never bring back a link that was just removed

    @property
    def ready(self) -> bool:
        return self.enabled and bool(self.bot)

    # ---------- Telegram ----------
    async def _call(self, method: str, timeout: float = 20, **body: Any) -> tuple[int, dict]:
        # errors never carry the address: it holds the bot's token
        try:
            async with self.session.post(f"https://api.telegram.org/bot{self.token}/{method}", json=body, timeout=aiohttp.ClientTimeout(total=timeout)) as r:
                return r.status, await r.json(content_type=None)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
            return 0, {"description": type(e).__name__}

    def say(self, chat: int, text: str, href: str = "") -> None:
        try:
            self.q.put_nowait((chat, text, href))
        except asyncio.QueueFull:
            log.warning("Telegram queue is full, a message was dropped")

    async def sender(self) -> None:
        while True:
            chat, text, href = await self.q.get()
            body: dict[str, Any] = {"chat_id": chat, "text": text[:4000], "link_preview_options": {"is_disabled": True}}
            if href:
                body["reply_markup"] = {"inline_keyboard": [[{"text": "Open in FlowRadar", "url": href}]]}
            for wait in (2, 5, 0):
                st, j = await self._call("sendMessage", **body)
                if st == 200:
                    break
                if st == 403 or (st == 400 and "chat not found" in str(j.get("description"))):
                    await self.forget_chat(chat)  # they blocked the bot
                    break
                if st == 400:
                    log.warning("Telegram refused a message: %s", j.get("description"))
                    break
                await asyncio.sleep(min(60, _num((j.get("parameters") or {}).get("retry_after"))) or wait)
            await asyncio.sleep(0.05)  # Telegram allows about 30 messages a second

    async def listener(self) -> None:
        offset, pause = 0, 5
        while True:
            if not self.bot:
                st, j = await self._call("getMe")
                if st != 200:
                    log.warning("Telegram bot is not reachable (%s)", j.get("description"))
                    await asyncio.sleep(300 if st in (401, 404) else 30)
                    continue
                self.bot = j["result"]["username"]
                log.info("Telegram alerts are on: @%s", self.bot)
            st, j = await self._updates(offset)
            if st != 200:
                await asyncio.sleep(pause)
                pause = min(60, pause * 2)
                continue
            pause = 5
            for u in j.get("result") or []:
                offset = max(offset, int(u["update_id"]) + 1)
                try:
                    await self.on_message(u.get("message") or {})
                except Exception as e:
                    log.warning("Telegram message failed: %s", type(e).__name__)

    async def _updates(self, offset: int) -> tuple[int, dict]:
        try:
            async with self.session.post(f"https://api.telegram.org/bot{self.token}/getUpdates", json={"offset": offset, "timeout": 25, "allowed_updates": ["message"]},
                                         timeout=aiohttp.ClientTimeout(total=40)) as r:
                return r.status, await r.json(content_type=None)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
            return 0, {"description": type(e).__name__}

    async def on_message(self, m: dict) -> None:
        chat = m.get("chat") or {}
        if chat.get("type") != "private":
            return
        cid = int(chat["id"])
        cmd, _, arg = str(m.get("text") or "").strip().partition(" ")
        uid = next((k for k, v in self.links.items() if v["chat"] == cid), None)
        if cmd == "/start" and arg:
            got = self.codes.pop(arg.strip(), None)
            if not got or got[1] < time.time():
                return self.say(cid, "This link has expired. Open Alerts in FlowRadar and press Connect Telegram again.", f"{SITE}/#/alerts")
            await self.connect(got[0], cid)
            return self.say(cid, "✅ Connected to FlowRadar.\n\nYour alerts now arrive here, even when FlowRadar is closed. You also get a short market summary every day at 8:30 in the morning, India time (03:00 UTC).\n\n"
                                 "/alerts shows your alerts\n/summary turns the daily summary on or off\n/stop disconnects\n\nFlowRadar never asks for your password, keys or money in this chat.")
        if not uid:
            return self.say(cid, "Hi! To get your alerts here, open Alerts in FlowRadar, sign in, and press Connect Telegram.", f"{SITE}/#/alerts")
        link = self.links[uid]
        if cmd == "/stop":
            await self.disconnect(uid)
            return self.say(cid, "Disconnected. You will get no more messages. You can connect again any time under Alerts in FlowRadar.")
        if cmd == "/summary":
            await self.set_summary(uid, not link["summary"])
            return self.say(cid, "Daily summary is on. It comes at 8:30 in the morning, India time." if link["summary"] else "Daily summary is off.")
        run = self.running(link)
        text = "Your alerts that are on:\n\n" + "\n".join(f"• {describe(r)}" for r in run) if run else "You have no alerts on."
        self.say(cid, text, f"{SITE}/#/alerts")

    # ---------- links ----------
    async def refresh(self) -> None:
        """Read links and plans from the database (an ended plan or deleted account counts within a minute)."""
        async with self._lock:
            await self._refresh()

    async def _refresh(self) -> None:
        rows = await self.users._q("SELECT t.user_id, t.chat_id, t.rules, t.summary, t.created, u.license FROM tg_links t JOIN users u ON u.id = t.user_id", (), True)
        old, new = self.links, {}
        for uid, chat, rules, summary, made, lic in rows:
            if uid in old and old[uid]["chat"] == int(chat):
                old[uid]["license"] = lic or ""
                new[uid] = old[uid]  # memory is newer than the table
            else:
                new[uid] = {"chat": int(chat), "rules": json.loads(rules or "null"), "summary": bool(summary), "made": int(made), "license": lic or ""}
        self.links = new

    async def connect(self, uid: str, chat: int) -> None:
        async with self._lock:
            await self._connect(uid, chat)

    async def _connect(self, uid: str, chat: int) -> None:
        for other in [k for k, v in self.links.items() if v["chat"] == chat and k != uid]:
            await self._drop(other)
        keep = self.links.get(uid)
        made = int(time.time() * 1000)
        await self.users._q("DELETE FROM tg_links WHERE user_id = ?", (uid,))
        await self.users._q("INSERT INTO tg_links (user_id, chat_id, rules, summary, created) VALUES (?, ?, ?, 1, ?)",
                            (uid, chat, json.dumps(keep["rules"] if keep else None), made))
        self.links.pop(uid, None)
        await self._refresh()

    async def disconnect(self, uid: str) -> None:
        async with self._lock:
            await self._drop(uid)

    async def _drop(self, uid: str) -> None:
        self.links.pop(uid, None)
        await self.users._q("DELETE FROM tg_links WHERE user_id = ?", (uid,))

    async def forget_chat(self, chat: int) -> None:
        for uid in [k for k, v in self.links.items() if v["chat"] == chat]:
            await self.disconnect(uid)

    async def set_summary(self, uid: str, on: bool) -> None:
        self.links[uid]["summary"] = on
        await self.users._q("UPDATE tg_links SET summary = ? WHERE user_id = ?", (int(on), uid))

    async def save_rules(self, uid: str) -> None:
        await self.users._q("UPDATE tg_links SET rules = ? WHERE user_id = ?", (json.dumps(self.links[uid]["rules"]), uid))

    def running(self, link: dict) -> list[dict]:
        a = self.payments.access(link["license"])
        return runnable(link["rules"] or [], a.tier, a.has("data"), self.payments.free_coins)

    def view(self, user: dict | None) -> dict:
        link = self.links.get(user["id"]) if user else None
        out: dict[str, Any] = {"ready": self.ready, "signed_in": bool(user), "linked": bool(link)}
        if link:
            keep = ("id", "kind", "symbol", "value", "dir", "repeat", "on", "created", "fired", "confirm", "pressure")
            out |= {"link": link["made"], "summary": link["summary"],
                    "rules": None if link["rules"] is None else [{k: r[k] for k in keep if k in r} for r in link["rules"]]}
        return out

    async def act(self, user: dict, action: str, body: dict) -> dict:
        uid = user["id"]
        if action == "link":
            now = time.time()
            self.codes = {k: v for k, v in self.codes.items() if v[1] > now and v[0] != uid}
            code = secrets.token_urlsafe(18)
            self.codes[code] = (uid, now + CODE_SEC)
            return {**self.view(user), "url": f"https://t.me/{self.bot}?start={code}"}
        if uid not in self.links:
            return self.view(user)
        if action == "rules":
            link = self.links[uid]
            link["rules"] = clean_rules(body.get("rules"), link["rules"] or [], int(time.time() * 1000))
            await self.save_rules(uid)
        elif action == "summary":
            await self.set_summary(uid, bool(body.get("on")))
        elif action == "test":
            self.say(self.links[uid]["chat"], "👋 This is a test from FlowRadar. Your alerts will look like this.")
        elif action == "unlink":
            await self.disconnect(uid)
        return self.view(user)

    # ---------- the check ----------
    async def tick(self, now: int) -> int:
        todo = {uid: run for uid, link in self.links.items() if (run := self.running(link))}
        syms = sorted({r["symbol"] for run in todo.values() for r in run})
        if not syms:
            self.state, self.last = {"hist": {}, "sig": {}}, now
            return 0
        # 3 s of overlap: a trade can reach this server a moment after the time printed on it
        feed = await self.feed(syms, max(self.last - 3000, now - 60_000))
        sent = 0
        for uid in todo:
            run = self.running(self.links[uid]) if uid in self.links else []  # again: a rule may have changed meanwhile
            hits, dirty = evaluate(run, feed, self.state, now)
            if hits and uid in self.links:
                r = hits[0][0]
                market = feed["coins"][r["symbol"]].get("market") or "futures"
                self.say(self.links[uid]["chat"], "\n\n".join(m for _, m in hits), f"{SITE}/#/coin/{market}/{r['symbol']}")
                sent += 1
            if dirty and uid in self.links:
                await self.save_rules(uid)
        remember(self.state, feed, now)
        self.last = now
        return sent

    async def daily(self, now: float) -> bool:
        t = time.gmtime(now)
        day = time.strftime("%Y-%m-%d", t)
        if not SUMMARY_HOUR <= t.tm_hour < SUMMARY_HOUR + 3 or getattr(self, "_day", "") == day:
            return False
        if await asyncio.to_thread(self.users.db.get, "tg.summary.day") == day:
            self._day = day
            return False
        chats = [v["chat"] for v in self.links.values() if v["summary"]]
        text = summary_text(*await self.note()) if chats else None
        self._day = day
        await asyncio.to_thread(self.users.db.put, "tg.summary.day", day)  # first, so a restart never sends it twice
        for c in chats if text else []:
            self.say(c, text or "", f"{SITE}/#/today")
        return bool(text)

    async def checker(self) -> None:
        fresh = 0.0
        while True:
            try:
                if time.time() - fresh >= 60:
                    await self.refresh()
                    fresh = time.time()
                await self.tick(int(time.time() * 1000))
                await self.daily(time.time())
            except Exception as e:
                log.warning("Telegram alert check failed: %s", e)
            await asyncio.sleep(5)

    def tasks(self) -> list:
        return [self.listener(), self.sender(), self.checker()] if self.enabled else []
