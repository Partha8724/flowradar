"""Password login. When APP_PASSWORD is set, the whole site (and trading) needs it.

Login returns a signed token (no database). The web app sends it as
`Authorization: Bearer <token>` and as `?token=` on the WebSocket.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import secrets
import struct
import time
from collections import defaultdict, deque

log = logging.getLogger("flowradar.auth")

LOCK_FAILS, LOCK_SEC = 5, 900  # 5 wrong tries from one address -> locked 15 minutes
GLOBAL_FAILS, GLOBAL_SEC = 30, 3600  # 30 wrong tries from anywhere in an hour -> owner login closed for an hour


def totp_now(secret_b32: str, t: float | None = None, step: int = 30) -> list[str]:
    """6-digit codes (RFC 6238, like Google Authenticator) for the previous, current and next 30 seconds."""
    key = base64.b32decode(secret_b32.upper().replace(" ", "") + "=" * (-len(secret_b32.replace(" ", "")) % 8))
    t = time.time() if t is None else t
    out = []
    for w in (-1, 0, 1):
        msg = struct.pack(">Q", int(t // step) + w)
        h = hmac.new(key, msg, hashlib.sha1).digest()
        o = h[-1] & 0x0F
        out.append(f"{(struct.unpack('>I', h[o:o + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}")
    return out


def clean_password(p: str) -> str:
    """The owner password as meant: no spaces around it, and no quotes if it was saved as "secret" or 'secret'."""
    p = (p or "").strip()
    if len(p) >= 2 and p[0] == p[-1] and p[0] in "\"'":
        p = p[1:-1].strip()
    return p


class Auth:
    def __init__(self, password: str, session_hours: int = 168, totp_secret: str = "") -> None:
        self.password = clean_password(password)
        self.totp_secret = totp_secret.strip()
        if self.totp_secret:
            try:
                totp_now(self.totp_secret)
            except Exception:
                log.error("OWNER_TOTP_SECRET is not a valid authenticator key - 2-step login is OFF")
                self.totp_secret = ""
        if self.password and len(self.password) < 12:
            log.warning("APP_PASSWORD is short (%d characters). Use 12+ characters for the owner password.", len(self.password))
        self._all_fails: deque = deque(maxlen=GLOBAL_FAILS)
        self.session_sec = session_hours * 3600
        # tokens survive restarts as long as the password stays the same
        self._key = hashlib.sha256(b"flowradar-session:" + self.password.encode()).digest() if self.password else secrets.token_bytes(32)
        self._fails: dict[str, deque] = defaultdict(lambda: deque(maxlen=20))

    @property
    def required(self) -> bool:
        return bool(self.password)

    @property
    def needs_code(self) -> bool:
        return bool(self.totp_secret)

    def blocked(self, ip: str) -> bool:
        """5 wrong tries per address = locked 15 minutes; 30 wrong tries in total per hour = login closed for everyone."""
        now = time.time()
        q = self._fails.get(ip)
        if q is not None:
            while q and now - q[0] > LOCK_SEC:
                q.popleft()
            if not q:
                self._fails.pop(ip, None)
        while self._all_fails and now - self._all_fails[0] > GLOBAL_SEC:
            self._all_fails.popleft()
        return (q is not None and len(q) >= LOCK_FAILS) or len(self._all_fails) >= GLOBAL_FAILS

    def login(self, password: str, ip: str, code: str = "") -> str | None:
        if not self.required:
            return self._issue()
        if self.blocked(ip):
            return None
        ok = hmac.compare_digest(password.strip().encode(), self.password.encode())  # a stray space from copy-paste or a phone keyboard
        if ok and self.totp_secret:
            c = "".join(ch for ch in str(code) if ch.isdigit())
            ok = any(hmac.compare_digest(c, x) for x in totp_now(self.totp_secret))
        if ok:
            self._fails.pop(ip, None)
            return self._issue()
        now = time.time()
        if len(self._fails) > 10_000:
            self._fails.clear()
        self._fails[ip].append(now)
        self._all_fails.append(now)
        log.warning("wrong owner login from %s (%d in the last hour)", ip, len(self._all_fails))
        return None

    def _issue(self) -> str:
        exp = str(int(time.time()) + self.session_sec)
        sig = hmac.new(self._key, exp.encode(), hashlib.sha256).digest()
        return exp + "." + base64.urlsafe_b64encode(sig).decode().rstrip("=")

    def check(self, token: str | None) -> bool:
        if not self.required:
            return True
        if not token or "." not in token:
            return False
        exp, sig = token.split(".", 1)
        if not exp.isdigit() or int(exp) < time.time():
            return False
        good = base64.urlsafe_b64encode(hmac.new(self._key, exp.encode(), hashlib.sha256).digest()).decode().rstrip("=")
        return hmac.compare_digest(sig, good)
