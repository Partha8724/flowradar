"""Optional Telegram alerts for very large trades and new HEAVY BUY / HEAVY SELL signals."""
from __future__ import annotations

import asyncio
import logging
import time

import aiohttp

from .config import Settings

log = logging.getLogger("flowradar.alerts")


def fmt_usd(v: float) -> str:
    if v >= 1e9:
        return f"${v / 1e9:.2f}B"
    if v >= 1e6:
        return f"${v / 1e6:.2f}M"
    if v >= 1e3:
        return f"${v / 1e3:.0f}K"
    return f"${v:.0f}"


class Alerter:
    def __init__(self, session: aiohttp.ClientSession, cfg: Settings) -> None:
        self.session = session
        self.cfg = cfg
        self.enabled = bool(cfg.telegram_bot_token and cfg.telegram_chat_id)
        self._last: dict[str, float] = {}
        self._q: asyncio.Queue[str] = asyncio.Queue(maxsize=200)
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        if self.enabled:
            self._task = asyncio.create_task(self._sender())
            log.info("Telegram alerts enabled")

    def _cool(self, key: str) -> bool:
        now = time.time()
        if now - self._last.get(key, 0) < self.cfg.alert_cooldown_sec:
            return False
        self._last[key] = now
        return True

    def whale(self, ev: dict) -> None:
        if not self.enabled or ev["usd"] < self.cfg.alert_whale_usd:
            return
        icon = "🟢" if ev["side"] == "BUY" else "🔴"
        self._push(f"{icon} WHALE {ev['side']} {ev['symbol']} ({ev['market']})\n{fmt_usd(ev['usd'])} at {ev['price']}")

    def position(self, ev: dict) -> None:
        if not self.enabled or ev["usd"] < self.cfg.alert_whale_usd:
            return
        if not self._cool(f"pos:{ev['symbol']}:{ev['kind']}"):
            return
        icon = {"NEW_LONGS": "🟢", "NEW_SHORTS": "🔴", "SHORTS_CLOSING": "⬆️", "LONGS_CLOSING": "⬇️"}.get(ev["kind"], "💥")
        self._push(f"{icon} Big traders {ev['text']} on {ev['symbol']} (futures)\n{fmt_usd(ev['usd'])} at {ev['price']}")

    def signal(self, market: str, symbol: str, old: str, new: str, row: dict) -> None:
        if not self.enabled or new not in ("HEAVY_BUY", "HEAVY_SELL") or old == new:
            return
        if not self._cool(f"sig:{market}:{symbol}:{new}"):
            return
        icon = "🚀" if new == "HEAVY_BUY" else "⚠️"
        self._push(
            f"{icon} {new.replace('_', ' ')} {symbol} ({market}, 5m)\n"
            f"Delta {fmt_usd(abs(row['delta_usd']))} {'net buy' if row['delta_usd'] > 0 else 'net sell'} · "
            f"buy {row['buy_pct']}% · volume x{row['spike']} vs normal · price {row['price']}"
        )

    def owner_note(self, text: str) -> None:
        """A message for the owner, like a UPI payment waiting to be checked (only when Telegram is set up)."""
        if self.enabled:
            self._push(text)

    def _push(self, text: str) -> None:
        try:
            self._q.put_nowait(text)
        except asyncio.QueueFull:
            pass

    async def _sender(self) -> None:
        url = f"https://api.telegram.org/bot{self.cfg.telegram_bot_token}/sendMessage"
        while True:
            text = await self._q.get()
            try:
                async with self.session.post(url, json={"chat_id": self.cfg.telegram_chat_id, "text": text}) as r:
                    if r.status == 429:
                        await asyncio.sleep(5)
            except Exception as e:  # alerts must never break the app
                log.warning("telegram send failed: %s", e)
            await asyncio.sleep(1.1)  # Telegram: ~1 msg/s per chat
