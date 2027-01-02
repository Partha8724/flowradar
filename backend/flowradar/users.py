"""Customer accounts: email + password, 6-digit codes sent by email, sign-in sessions.

- Saved in the same kind of database as the bot history (tradedb.TradeDB): Postgres when DATABASE_URL is set,
  otherwise a SQLite file. Render's free plan wipes the SQLite file, so there accounts need DATABASE_URL.
- Passwords: scrypt from Python's standard library (salted, slow on purpose). Never stored or logged in plain text.
- Sessions and codes: the browser keeps a random token; the database keeps only its SHA-256.
- Plans stay the signed license keys from payments.py; an account just remembers its newest key.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import re
import secrets
import time
from email.utils import parseaddr
from typing import Any

import aiohttp

from .tradedb import TradeDB

log = logging.getLogger("flowradar.users")

EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,24}$")
SESSION_DAYS = 30
CODE_MINUTES = 15
CODE_TRIES = 5          # wrong codes before the code stops working
LOGIN_FAILS = 5         # wrong passwords per email in 15 minutes
SENDS_PER_HOUR = 5      # code emails per address per hour
SCRYPT = {"n": 2**15, "r": 8, "p": 1}  # about 32 MB of memory per hash
_hash_slots = asyncio.Semaphore(2)    # the free server has little CPU: hash at most two at a time


class UserError(ValueError):
    """A message that is safe to show the visitor."""


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def norm_email(e: str) -> str:
    e = (e or "").strip().lower()
    if not EMAIL_RE.match(e):
        raise UserError("Enter a valid email address.")
    return e


def check_new_password(pw: str, email: str) -> None:
    if len(pw) < 10:
        raise UserError("Use at least 10 characters for your password.")
    if len(pw) > 200:
        raise UserError("That password is too long.")
    if pw.lower() in (email, email.split("@")[0]) or pw.lower() in ("password123", "1234567890", "qwertyuiop"):
        raise UserError("Choose a password that is harder to guess.")


def _hash_pw(pw: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, maxmem=128 * 1024 * 1024, **SCRYPT)
    return f"scrypt${SCRYPT['n']}${SCRYPT['r']}${SCRYPT['p']}${salt.hex()}${h.hex()}"


def _check_pw(pw: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, h = stored.split("$")
        got = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), maxmem=128 * 1024 * 1024)
        return hmac.compare_digest(got.hex(), h)
    except (ValueError, TypeError):
        return False


_DUMMY = _hash_pw(secrets.token_hex(8))  # checked when the email is unknown, so both answers take the same time


class Users:
    def __init__(self, database_url: str, sqlite_path: Any, session: aiohttp.ClientSession | None,
                 resend_key: str = "", mail_from: str = "", enabled: bool = True, brevo_key: str = "") -> None:
        self.db = TradeDB(database_url, sqlite_path)  # its own connection, so bot writes never slow a sign-in
        self.session, self.resend_key, self.mail_from = session, resend_key.strip(), mail_from.strip()
        self.brevo_key = brevo_key.strip()  # Brevo wins when both keys are set
        self.enabled = enabled and self.db.ok
        self._fails: dict[str, list[float]] = {}
        self._sends: dict[str, list[float]] = {}
        self._jobs: set[asyncio.Task] = set()
        if self.db.ok:
            self._schema()

    @property
    def can_email(self) -> bool:
        return bool((self.brevo_key or self.resend_key) and self.mail_from)

    def _mail_request(self, email: str, subject: str, text: str) -> tuple[str, dict, dict]:
        """URL, headers and JSON for one plain-text email, through Brevo if its key is set, otherwise Resend."""
        if self.brevo_key:
            name, addr = parseaddr(self.mail_from)  # "FlowRadar <login@x.org>" or a bare address
            sender = {"email": addr or self.mail_from}
            if name:
                sender["name"] = name
            return ("https://api.brevo.com/v3/smtp/email", {"api-key": self.brevo_key, "accept": "application/json"},
                    {"sender": sender, "to": [{"email": email}], "subject": subject, "textContent": text})
        return ("https://api.resend.com/emails", {"Authorization": f"Bearer {self.resend_key}"},
                {"from": self.mail_from, "to": [email], "subject": subject, "text": text})

    # ---------- database ----------
    def _schema(self) -> None:
        x = self.db._exec
        x("""CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, pw TEXT NOT NULL,
             verified INTEGER NOT NULL DEFAULT 0, trial_used INTEGER NOT NULL DEFAULT 0, license TEXT,
             created BIGINT NOT NULL, last_login BIGINT)""")
        x("CREATE TABLE IF NOT EXISTS user_sessions (id TEXT PRIMARY KEY, user_id TEXT NOT NULL, created BIGINT, expires BIGINT, ip TEXT)")
        x("CREATE INDEX IF NOT EXISTS user_sessions_user ON user_sessions (user_id)")
        x("""CREATE TABLE IF NOT EXISTS user_codes (email TEXT NOT NULL, purpose TEXT NOT NULL, code TEXT NOT NULL,
             expires BIGINT NOT NULL, tries INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (email, purpose))""")
        # every license key ever linked to an account, so one key can't be shared between accounts
        x("CREATE TABLE IF NOT EXISTS user_licenses (license_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, plan TEXT, exp BIGINT, created BIGINT)")
        # one-way hashes of the emails of deleted accounts that had used the free trial, so deleting an account
        # and signing up again doesn't give a second trial (said on the privacy and delete-account pages)
        x("CREATE TABLE IF NOT EXISTS chart_desks (user_id TEXT PRIMARY KEY, revision BIGINT NOT NULL, payload TEXT NOT NULL)")
        x("CREATE TABLE IF NOT EXISTS used_trials (email_hash TEXT PRIMARY KEY, created BIGINT)")
        # the Telegram chat an account gets its alerts in (tgalerts.py)
        x("""CREATE TABLE IF NOT EXISTS tg_links (user_id TEXT PRIMARY KEY, chat_id BIGINT NOT NULL, rules TEXT,
             summary INTEGER NOT NULL DEFAULT 1, created BIGINT NOT NULL)""")

    async def _q(self, sql: str, args: tuple = (), fetch: bool = False) -> list:
        return await asyncio.to_thread(self.db._exec, sql, args, False, fetch)

    async def _user_by_email(self, email: str) -> dict | None:
        r = await self._q("SELECT id, email, pw, verified, trial_used, license FROM users WHERE email = ?", (email,), True)
        return dict(zip(("id", "email", "pw", "verified", "trial_used", "license"), r[0])) if r else None

    async def get(self, uid: str) -> dict | None:
        return await self._user_by_id(uid)

    async def _user_by_id(self, uid: str) -> dict | None:
        r = await self._q("SELECT id, email, pw, verified, trial_used, license FROM users WHERE id = ?", (uid,), True)
        return dict(zip(("id", "email", "pw", "verified", "trial_used", "license"), r[0])) if r else None

    # ---------- limits ----------
    def _recent(self, book: dict[str, list[float]], key: str, window: float) -> list[float]:
        now = time.time()
        if len(book) > 10_000:
            book.clear()
        recent = [t for t in book.get(key, []) if now - t < window]
        if recent:
            book[key] = recent
        else:
            book.pop(key, None)
        return recent

    def _check_fails(self, key: str) -> None:
        if len(self._recent(self._fails, key, 900)) >= LOGIN_FAILS:
            raise UserError("Too many wrong tries. Wait 15 minutes, or reset your password.")

    # ---------- codes ----------
    def _check_sends(self, email: str, ip: str) -> None:
        if not self.can_email:
            raise UserError("Email is not set up on this server yet.")
        if len(self._recent(self._sends, email, 3600)) >= SENDS_PER_HOUR or len(self._recent(self._sends, "ip:" + ip, 3600)) >= 20:
            raise UserError("Too many codes were sent. Try again in an hour.")

    def _reserve_send(self, email: str, ip: str) -> None:
        self._check_sends(email, ip)
        self._sends.setdefault(email, []).append(time.time())
        self._sends.setdefault("ip:" + ip, []).append(time.time())

    def _send_later(self, email: str, purpose: str, ip: str) -> None:
        """Send the code in the background, so the answer takes the same time whether or not the email has an account.
        The caller has already counted it with _reserve_send."""
        async def run() -> None:
            try:
                await self._send_code(email, purpose, ip, reserved=True)
            except Exception as e:  # the caller already answered; just log it
                log.warning("code email (%s) not sent: %s", purpose, e)
        t = asyncio.create_task(run())
        self._jobs.add(t)
        t.add_done_callback(self._jobs.discard)

    async def drain(self, timeout: float = 15) -> None:
        """Wait for code emails still being sent, so a restart doesn't cut them off."""
        if self._jobs:
            await asyncio.wait(list(self._jobs), timeout=timeout)

    async def _send_code(self, email: str, purpose: str, ip: str, reserved: bool = False) -> None:
        if not reserved:
            self._reserve_send(email, ip)
        code = f"{secrets.randbelow(10**6):06d}"
        await self._q("DELETE FROM user_codes WHERE email = ? AND purpose = ?", (email, purpose))
        await self._q("INSERT INTO user_codes (email, purpose, code, expires, tries) VALUES (?, ?, ?, ?, 0)",
                      (email, purpose, _sha(email + ":" + code), int(time.time()) + CODE_MINUTES * 60))
        subject = "Your FlowRadar code" if purpose == "verify" else "Reset your FlowRadar password"
        what = "confirm your email" if purpose == "verify" else "set a new password"
        text = (f"Your FlowRadar code is {code}\n\nType it on FlowRadar to {what}. It works for {CODE_MINUTES} minutes.\n\n"
                "If you didn't ask for this, you can ignore this email. Nobody from FlowRadar will ever ask you for this code.")
        url, headers, body = self._mail_request(email, subject, text)
        async with self.session.post(url, headers=headers, json=body, timeout=aiohttp.ClientTimeout(total=15)) as r:
            if r.status >= 300:
                log.error("code email to %s failed: HTTP %s %s", email[:3] + "***", r.status, (await r.text())[:200])
                raise UserError("We couldn't send the email just now. Try again in a minute.")

    async def _use_code(self, email: str, purpose: str, code: str) -> None:
        r = await self._q("SELECT code, expires, tries FROM user_codes WHERE email = ? AND purpose = ?", (email, purpose), True)
        if not r:
            raise UserError("Ask for a new code.")
        stored, expires, tries = r[0]
        if time.time() > expires or tries >= CODE_TRIES:
            await self._q("DELETE FROM user_codes WHERE email = ? AND purpose = ?", (email, purpose))
            raise UserError("This code has expired. Ask for a new one.")
        if not hmac.compare_digest(stored, _sha(email + ":" + re.sub(r"\D", "", code or ""))):
            await self._q("UPDATE user_codes SET tries = tries + 1 WHERE email = ? AND purpose = ?", (email, purpose))
            raise UserError("That code is not right.")
        await self._q("DELETE FROM user_codes WHERE email = ? AND purpose = ?", (email, purpose))

    # ---------- sessions ----------
    async def _new_session(self, uid: str, ip: str) -> str:
        token = "FU-" + secrets.token_urlsafe(32)
        now = int(time.time())
        await self._q("INSERT INTO user_sessions (id, user_id, created, expires, ip) VALUES (?, ?, ?, ?, ?)",
                      (_sha(token), uid, now, now + SESSION_DAYS * 86400, ip[:64]))
        await self._q("UPDATE users SET last_login = ? WHERE id = ?", (now, uid))
        await self._q("DELETE FROM user_sessions WHERE expires < ?", (now,))
        return token

    async def user_for(self, token: str | None) -> dict | None:
        """The signed-in user for a request's X-FR-User token, or None."""
        if not self.enabled or not token or not token.startswith("FU-") or len(token) > 100:
            return None
        r = await self._q("SELECT user_id, expires FROM user_sessions WHERE id = ?", (_sha(token),), True)
        if not r or r[0][1] < time.time():
            return None
        return await self._user_by_id(r[0][0])

    async def sign_out(self, token: str, everywhere: bool = False) -> None:
        u = await self.user_for(token)
        if u and everywhere:
            await self._q("DELETE FROM user_sessions WHERE user_id = ?", (u["id"],))
        else:
            await self._q("DELETE FROM user_sessions WHERE id = ?", (_sha(token or ""),))

    # ---------- flows ----------
    async def sign_up(self, email: str, pw: str, ip: str) -> None:
        email = norm_email(email)
        check_new_password(pw, email)
        # Counted before anything is saved (blocked sign-ups leave no rows), and counted for every email,
        # so the hourly limit can't be used to test which emails have accounts.
        self._reserve_send(email, ip)
        async with _hash_slots:
            h = await asyncio.to_thread(_hash_pw, pw)  # hash every time, so the answer takes the same time
        now = int(time.time())
        await self._q("DELETE FROM users WHERE verified = 0 AND created < ?", (now - 7 * 86400,))  # old unconfirmed sign-ups
        u = await self._user_by_email(email)
        if u and u["verified"]:
            # One write here too, like a new sign-up, so the answer takes the same time and nobody can
            # test which emails have accounts. It changes nothing.
            await self._q("UPDATE users SET created = created WHERE id = ?", (u["id"],))
            return
        if u:
            await self._q("UPDATE users SET pw = ? WHERE id = ?", (h, u["id"]))
        else:
            had_trial = await self._q("SELECT 1 FROM used_trials WHERE email_hash = ?", (_sha(email),), True)
            await self._q("INSERT INTO users (id, email, pw, verified, trial_used, created) VALUES (?, ?, ?, 0, ?, ?)",
                          (secrets.token_hex(12), email, h, 1 if had_trial else 0, now))
        self._send_later(email, "verify", ip)

    async def verify(self, email: str, code: str, ip: str) -> tuple[str, dict]:
        email = norm_email(email)
        await self._use_code(email, "verify", code)
        u = await self._user_by_email(email)
        if not u:
            raise UserError("Ask for a new code.")
        await self._q("UPDATE users SET verified = 1 WHERE id = ?", (u["id"],))
        return await self._new_session(u["id"], ip), await self._user_by_id(u["id"])

    async def sign_in(self, email: str, pw: str, ip: str) -> tuple[str, dict] | None:
        """Returns (token, user), or None when the email still needs its code (a new code was sent)."""
        email = norm_email(email)
        key = email + "|" + ip
        self._check_fails(key)
        u = await self._user_by_email(email)
        async with _hash_slots:
            ok = await asyncio.to_thread(_check_pw, pw, u["pw"] if u else _DUMMY)
        if not u or not ok:
            self._fails.setdefault(key, []).append(time.time())
            await asyncio.sleep(1.0)
            raise UserError("Wrong email or password.")
        self._fails.pop(key, None)
        if not u["verified"]:
            await self._send_code(email, "verify", ip)
            return None
        return await self._new_session(u["id"], ip), u

    async def forgot(self, email: str, ip: str) -> None:
        email = norm_email(email)
        self._reserve_send(email, ip)  # counted the same whether or not the email has an account
        if await self._user_by_email(email):
            self._send_later(email, "reset", ip)
        # same answer either way

    async def reset(self, email: str, code: str, pw: str, ip: str) -> tuple[str, dict]:
        email = norm_email(email)
        check_new_password(pw, email)
        await self._use_code(email, "reset", code)
        u = await self._user_by_email(email)
        if not u:
            raise UserError("Ask for a new code.")
        async with _hash_slots:
            h = await asyncio.to_thread(_hash_pw, pw)
        # a reset also proves the email, and signs out every other device
        await self._q("UPDATE users SET pw = ?, verified = 1 WHERE id = ?", (h, u["id"]))
        await self._q("DELETE FROM user_sessions WHERE user_id = ?", (u["id"],))
        self._fails.pop(email + "|" + ip, None)
        return await self._new_session(u["id"], ip), u

    async def change_password(self, user: dict, old: str, new: str, token: str) -> None:
        check_new_password(new, user["email"])
        async with _hash_slots:
            if not await asyncio.to_thread(_check_pw, old, user["pw"]):
                raise UserError("Your current password is not right.")
            h = await asyncio.to_thread(_hash_pw, new)
        await self._q("UPDATE users SET pw = ? WHERE id = ?", (h, user["id"]))
        await self._q("DELETE FROM user_sessions WHERE user_id = ? AND id <> ?", (user["id"], _sha(token)))

    async def delete_account(self, user: dict, pw: str) -> None:
        """Delete the account for good: the user row, every sign-in, pending codes and the list of linked license keys.
        Kept: a one-way hash of the email if the free trial was used (so it can't be claimed twice).
        Asks for the password again, so a phone left signed in can't be used to delete someone's account.
        A license key itself is not cancelled: the plan keeps working in any browser that still has the key."""
        key = "delete|" + user["id"]
        self._check_fails(key)
        async with _hash_slots:
            ok = await asyncio.to_thread(_check_pw, pw, user["pw"])
        if not ok:
            self._fails.setdefault(key, []).append(time.time())
            await asyncio.sleep(1.0)
            raise UserError("Your password is not right.")
        self._fails.pop(key, None)
        if user.get("trial_used"):
            await self._q("DELETE FROM used_trials WHERE email_hash = ?", (_sha(user["email"]),))
            await self._q("INSERT INTO used_trials (email_hash, created) VALUES (?, ?)", (_sha(user["email"]), int(time.time())))
        await self._q("DELETE FROM user_sessions WHERE user_id = ?", (user["id"],))
        await self._q("DELETE FROM user_licenses WHERE user_id = ?", (user["id"],))
        await self._q("DELETE FROM chart_desks WHERE user_id = ?", (user["id"],))
        await self._q("DELETE FROM tg_links WHERE user_id = ?", (user["id"],))
        await self._q("DELETE FROM user_codes WHERE email = ?", (user["email"],))
        await self._q("DELETE FROM users WHERE id = ?", (user["id"],))

    # ---------- plans ----------
    async def save_license(self, user: dict, token: str, lic: dict, current_exp: int = 0) -> None:
        """Remember a license on the account. current_exp = when the account's present plan ends; a key that
        ends sooner is still linked (so nobody else can use it) but doesn't replace the longer plan."""
        owner = await self._q("SELECT user_id FROM user_licenses WHERE license_id = ?", (lic["id"],), True)
        if owner and owner[0][0] != user["id"]:
            raise UserError("This license key is already linked to another account.")
        if not owner:
            await self._q("INSERT INTO user_licenses (license_id, user_id, plan, exp, created) VALUES (?, ?, ?, ?, ?)",
                          (lic["id"], user["id"], lic.get("plan", ""), int(lic.get("exp", 0)), int(time.time())))
        if int(lic.get("exp", 0)) >= current_exp:
            await self._q("UPDATE users SET license = ? WHERE id = ?", (token, user["id"]))

    async def mark_trial(self, user: dict) -> None:
        await self._q("UPDATE users SET trial_used = 1 WHERE id = ?", (user["id"],))

    @staticmethod
    def public(user: dict) -> dict:
        return {"email": user["email"], "verified": bool(user["verified"]), "trial_used": bool(user["trial_used"])}
