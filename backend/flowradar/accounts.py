"""Binance DEMO keys added from the website.

- Anyone can connect their own Binance demo key (demo.binance.com -> Demo Trading API).
- The key is tested against Binance's DEMO servers first; keys that don't work there are refused,
  so real-money keys can't be added from the website (those stay in the owner's .env + password).
- The browser gets a random account token (kept in that browser). The server only stores a hash of
  the token, and the API secret encrypted with a server-side key (data/secret.key).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

log = logging.getLogger("flowradar.accounts")


def _id(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()[:32]


def mask(key: str) -> str:
    return key[:4] + "…" + key[-4:] if len(key) > 10 else "…"


class AccountStore:
    def __init__(self, data_dir: str, max_accounts: int = 50) -> None:
        self.dir = Path(data_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.max_accounts = max_accounts
        kf = self.dir / "secret.key"
        if not kf.exists():
            kf.write_bytes(Fernet.generate_key())
            try:
                os.chmod(kf, 0o600)
            except OSError:
                pass
        self.fernet = Fernet(kf.read_bytes().strip())
        self.file = self.dir / "accounts.json"
        self.items: dict[str, dict] = {}
        if self.file.exists():
            try:
                self.items = json.loads(self.file.read_text())
            except (OSError, ValueError) as e:
                log.warning("could not read accounts (%s)", e)

    def _save(self) -> None:
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.items))
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        tmp.replace(self.file)

    def add(self, api_key: str, api_secret: str, label: str = "", kind: str = "demo", pin: str = "",
            terms_version: str = "", info: dict | None = None) -> tuple[str, str]:
        """Returns (browser token, account id). kind = demo | live. Live accounts need a PIN."""
        if len(self.items) >= self.max_accounts:
            raise ValueError("This server already has the maximum number of connected accounts.")
        token = secrets.token_urlsafe(32)
        aid = _id(token)
        it = {
            "key": api_key, "secret": self.fernet.encrypt(api_secret.encode()).decode(),
            "label": label[:40], "created": int(time.time()), "mask": mask(api_key), "kind": kind,
            "info": info or {},
        }
        if kind == "live":
            salt = secrets.token_bytes(16)
            it["pin"] = salt.hex() + ":" + hashlib.scrypt(pin.encode(), salt=salt, n=2**14, r=8, p=1).hex()
            it["terms_version"], it["terms_at"] = terms_version, int(time.time())
        self.items[aid] = it
        self._save()
        return token, aid

    def check_pin(self, aid: str, pin: str) -> bool:
        """PIN for real-money orders; 5 wrong PINs lock the account for 15 minutes."""
        it = self.items.get(aid)
        if not it or "pin" not in it:
            return False
        if it.get("locked_until", 0) > time.time():
            raise ValueError("Too many wrong PINs - real trading is locked for 15 minutes.")
        salt_hex, h = it["pin"].split(":", 1)
        ok = hmac.compare_digest(hashlib.scrypt(str(pin).encode(), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1).hex(), h)
        if ok:
            it["fails"] = 0
        else:
            it["fails"] = it.get("fails", 0) + 1
            if it["fails"] >= 5:
                it["locked_until"], it["fails"] = time.time() + 900, 0
        self._save()
        return ok

    def lookup(self, token: str | None) -> tuple[str, dict] | None:
        if not token or len(token) > 100:
            return None
        aid = _id(token)
        it = self.items.get(aid)
        return (aid, it) if it else None

    def keys(self, aid: str) -> tuple[str, str] | None:
        it = self.items.get(aid)
        if not it:
            return None
        try:
            return it["key"], self.fernet.decrypt(it["secret"].encode()).decode()
        except InvalidToken:
            log.warning("account %s: secret can't be decrypted (secret.key changed?)", aid[:6])
            return None

    def remove(self, aid: str) -> None:
        if self.items.pop(aid, None) is not None:
            self._save()

    def public(self, aid: str) -> dict:
        it = self.items.get(aid) or {}
        return {"id": aid[:8], "key": it.get("mask"), "label": it.get("label", ""), "created": it.get("created"),
                "kind": it.get("kind", "demo"), "info": it.get("info", {}), "terms_version": it.get("terms_version")}


