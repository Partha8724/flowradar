"""Password login. When APP_PASSWORD is set, the whole site (and trading) needs it.

Login returns a signed token (no database). The web app sends it as
`Authorization: Bearer <token>` and as `?token=` on the WebSocket.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque


class Auth:
    def __init__(self, password: str, session_hours: int = 168) -> None:
        self.password = password
        self.session_sec = session_hours * 3600
        # tokens survive restarts as long as the password stays the same
        self._key = hashlib.sha256(b"flowradar-session:" + password.encode()).digest() if password else secrets.token_bytes(32)
        self._fails: dict[str, deque] = defaultdict(lambda: deque(maxlen=20))

    @property
    def required(self) -> bool:
        return bool(self.password)

    def blocked(self, ip: str) -> bool:
        """Max 5 wrong passwords per 10 minutes per IP."""
        now = time.time()
        q = self._fails[ip]
        while q and now - q[0] > 600:
            q.popleft()
        return len(q) >= 5

    def login(self, password: str, ip: str) -> str | None:
        if not self.required:
            return self._issue()
        if self.blocked(ip):
            return None
        if hmac.compare_digest(password.encode(), self.password.encode()):
            self._fails.pop(ip, None)
            return self._issue()
        self._fails[ip].append(time.time())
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
