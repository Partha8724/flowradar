"""Health watch: tells the owner when something breaks, before visitors notice.

Every 30 seconds it checks:
  * live market data: the newest message from Binance's streams is under 2 minutes old
  * the coin list loaded (no universe error)
  * Signals price history answers
  * server errors: 5 or more ERROR log lines in 10 minutes
  * browser errors: 20 or more error reports from visitors' pages in 10 minutes

A problem that lasts 2 checks in a row (about a minute) is sent once, and "fixed" is sent when it clears.
Where it goes, all optional and free:
  OPS_TELEGRAM_CHAT_ID   your own Telegram chat id (uses TELEGRAM_BOT_TOKEN), never the public alerts channel
  ALERT_WEBHOOK_URL      a Discord or Slack incoming-webhook URL
  OPS_ALERT_EMAIL        an email address, sent through the Brevo / Resend key the sign-in codes already use
GET /healthz/deep answers 503 when visitors would see no live data or no coins (200 otherwise, with any smaller
problem names listed), for UptimeRobot,
Better Stack or the GitHub "Uptime check" workflow. /healthz stays a plain 200 for Render's own health check,
so a Binance outage never makes Render restart the server.
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from typing import Any, Callable

log = logging.getLogger("flowradar.monitor")

STALE_SEC = 120
WINDOW_SEC = 600
SERVER_ERRORS = 5
BROWSER_ERRORS = 20
CONFIRM_CHECKS = 2
CHECK_EVERY = 30


class ErrorCounter(logging.Handler):
    """Remembers when ERROR (and worse) log lines happened, and from which part of the server."""

    def __init__(self) -> None:
        super().__init__(level=logging.ERROR)
        self.events: deque[tuple[float, str]] = deque(maxlen=500)

    def emit(self, record: logging.LogRecord) -> None:
        if record.name.startswith("flowradar.monitor"):
            return  # never count our own alert failures
        self.events.append((record.created, record.name))

    def recent(self, now: float, window: float = WINDOW_SEC) -> list[tuple[float, str]]:
        return [e for e in self.events if now - e[0] <= window]


class Monitor:
    def __init__(self, *, markets: Callable[[], dict[str, dict]], universe_error: Callable[[], str | None],
                 signals_error: Callable[[], str], notify: Callable[[str], Any], started: float | None = None) -> None:
        """markets(): {market: {"symbols": n, "last_message_at": unix time or 0}} for each live market."""
        self.markets = markets
        self.universe_error = universe_error
        self.signals_error = signals_error
        self.notify = notify
        self.started = time.time() if started is None else started
        self.errors = ErrorCounter()
        self.browser: deque[tuple[float, str]] = deque(maxlen=1000)  # (time, visitor ip)
        self.seen: dict[str, int] = {}  # problem key -> checks in a row
        self.open: dict[str, str] = {}  # problems already sent: key -> text
        self.current: dict[str, str] = {}
        self.checked_at = 0.0

    def browser_error(self, ip: str, now: float | None = None) -> None:
        self.browser.append((time.time() if now is None else now, ip))

    def problems(self, now: float | None = None) -> dict[str, str]:
        now = time.time() if now is None else now
        out: dict[str, str] = {}
        warming = now - self.started < 180  # streams take a moment to connect after a start
        for m, st in self.markets().items():
            last = st.get("last_message_at") or 0
            if not st.get("symbols") or warming:
                continue
            age = now - last if last else now - self.started
            if age > STALE_SEC:
                out[f"data:{m}"] = f"Live {m} market data stopped: no message from Binance for {int(age // 60)} min."
        ue = self.universe_error()
        if ue and not warming:
            out["universe"] = "The coin list can't be loaded from Binance, so pages may be empty."
        se = self.signals_error()
        if se and not warming:
            out["signals"] = "Signals can't get price history from Binance or the backup exchanges."
        errs = self.errors.recent(now)
        if len(errs) >= SERVER_ERRORS:
            parts = sorted({n.replace("flowradar.", "") for _, n in errs})
            out["errors"] = f"{len(errs)} server errors in the last 10 minutes (in: {', '.join(parts)[:120]}). Check the Render logs."
        br = [e for e in self.browser if now - e[0] <= WINDOW_SEC]
        if len(br) >= BROWSER_ERRORS and len({ip for _, ip in br}) >= 3:
            out["browser"] = f"{len(br)} error reports from {len({ip for _, ip in br})} visitors' browsers in 10 minutes. Check the Render logs for 'browser error'."
        return out

    def check(self, now: float | None = None) -> list[str]:
        """One round. Returns the messages it sent (for tests)."""
        now = time.time() if now is None else now
        found = self.problems(now)
        self.current = found
        self.checked_at = now
        sent: list[str] = []
        for k in list(self.seen):
            if k not in found:
                del self.seen[k]
        for k, text in found.items():
            self.seen[k] = self.seen.get(k, 0) + 1
            if self.seen[k] >= CONFIRM_CHECKS and k not in self.open:
                self.open[k] = text
                sent.append(f"FlowRadar problem: {text}")
        for k in [k for k in self.open if k not in found]:
            sent.append(f"FlowRadar fixed: {self.open.pop(k)}")
        for msg in sent:
            try:
                self.notify(msg)
            except Exception:  # an alert must never break the server
                log.warning("could not send alert", exc_info=True)
        return sent

    def status(self) -> dict:
        """ok is False only for problems visitors see right away (no live data, no coin list). Error counts and
        Signals are sent to the owner but don't fail the uptime check, so one noisy log can't keep it red."""
        hard = [k for k in self.current if k.startswith("data:") or k == "universe"]
        return {"ok": not hard, "problems": sorted(self.current), "checked_at": int(self.checked_at)}

    async def run(self) -> None:
        while True:
            await asyncio.sleep(CHECK_EVERY)
            try:
                self.check()
            except Exception:
                log.warning("health check failed", exc_info=True)


class OpsNotifier:
    """Sends a short owner alert to every channel that is set up. Each send is in the background."""

    def __init__(self, session: Any, *, telegram_token: str = "", telegram_chat: str = "", webhook: str = "",
                 email: str = "", mail_request: Callable[[str, str, str], tuple[str, dict, dict]] | None = None) -> None:
        self.session = session
        self.telegram_token, self.telegram_chat = telegram_token.strip(), telegram_chat.strip()
        self.webhook, self.email = webhook.strip(), email.strip()
        self.mail_request = mail_request
        self.tasks: set[asyncio.Task] = set()

    @property
    def channels(self) -> list[str]:
        out = []
        if self.telegram_token and self.telegram_chat:
            out.append("telegram")
        if self.webhook:
            out.append("webhook")
        if self.email and self.mail_request:
            out.append("email")
        return out

    def __call__(self, text: str) -> None:
        log.warning("ALERT %s", text)  # always in the server log, even with no channel set up
        for ch in self.channels:
            t = asyncio.create_task(self._send(ch, text))
            self.tasks.add(t)
            t.add_done_callback(self.tasks.discard)

    async def _send(self, ch: str, text: str) -> None:
        try:
            if ch == "telegram":
                url, headers, body = f"https://api.telegram.org/bot{self.telegram_token}/sendMessage", {}, {"chat_id": self.telegram_chat, "text": text}
            elif ch == "webhook":
                url, headers, body = self.webhook, {}, {"content": text, "text": text}  # Discord reads content, Slack reads text
            else:
                assert self.mail_request is not None
                url, headers, body = self.mail_request(self.email, text[:90], text + "\n\nSent by FlowRadar's health watch.")
            async with self.session.post(url, json=body, headers=headers) as r:
                if r.status >= 300:
                    log.warning("alert via %s answered HTTP %s", ch, r.status)
        except Exception as e:
            log.warning("alert via %s failed: %s", ch, str(e)[:120])
