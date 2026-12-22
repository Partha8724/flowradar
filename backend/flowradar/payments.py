"""Subscriptions paid in USDT, checked straight on the blockchain (no payment company, no fees).

How it works
- A customer picks a plan. FlowRadar makes an INVOICE: your wallet address + an exact amount with a unique tail
  (e.g. 9.9937 USDT) so each payment can be recognised, valid for 60 minutes.
- The customer sends exactly that amount (TRC20 on Tron, or BEP20 on BNB Smart Chain) to your wallet.
- FlowRadar looks at your wallet's incoming USDT transfers (TronGrid / BSC RPC). When it finds the exact amount after the
  invoice was created, it issues a LICENSE.
- Invoices and licenses are signed tokens (HMAC with LICENSE_SECRET), kept by the customer's browser. The server does not
  need a database, so nothing is lost when a free cloud server restarts. Keep LICENSE_SECRET the same forever.

Money never passes through FlowRadar: it goes straight from the customer's wallet to yours.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import secrets
import time
from dataclasses import dataclass
from typing import Any

import re
from pathlib import Path

import aiohttp

log = logging.getLogger("flowradar.payments")

USDT_TRC20_CONTRACT = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"  # Tether USD on Tron (6 decimals)
USDT_BEP20_CONTRACT = "0x55d398326f99059ff775485246999027b3197955"  # Binance-Peg BSC-USD (18 decimals)
TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"  # keccak("Transfer(address,address,uint256)")

# THE feature map: every paid feature and the cheapest plan that includes it. The server's plan checks, the
# lock screens and the Pricing table all come from this one list (the web app reads it from /api/billing).
FEATURES: dict[str, dict] = {
    "data": {"name": "All coins live: scanner, heatmaps, liquidation map, 4 charts on one screen, whales, big orders, Today", "plan": "lite"},
    "alerts": {"name": "Alerts: price, % moves, whales, order flow, liquidations (1 free, 5 on Lite, 20 on Pro)", "plan": "lite"},
    "learn": {"name": "Chart school: demand & supply, gaps, liquidity finder, every coin", "plan": "lite"},
    "forex": {"name": "Live gold, silver & EUR/USD (every pair with your MT5 broker)", "plan": "pro"},
    "positions": {"name": "Big traders: longs, shorts, liquidations", "plan": "pro"},
    "signals": {"name": "Master Trader & bot live signals", "plan": "pro"},
}
PLAN_ORDER = ["lite", "pro"]
ALL_FEATURES = list(FEATURES)

TRIAL_MONTH_DAYS = 30.0  # "1 month free"
OLD_TRIAL_DAYS = 3.0  # the trial length before the one-month trial
TRIAL_MONTH_FLAG = "trial_month_v1"
# Trials per network. Without accounts the network is the only guard (2 in 30 days). With accounts each confirmed
# email gets one trial, so the network limit only stops bursts: mobile networks in India put many people on one address.
TRIALS_PER_NETWORK, NETWORK_WINDOW = 2, 30 * 86400
TRIALS_PER_NETWORK_ACCOUNTS, NETWORK_WINDOW_ACCOUNTS = 5, 86400


def telegram_username(v: str | None) -> str | None:
    """'@name', 'name', 't.me/name' or 'https://t.me/name' -> 'name'; None if it is not a valid Telegram username."""
    v = (v or "").strip()
    if not v:
        return None
    m = re.fullmatch(r"(?:https?://)?(?:t\.me/|telegram\.me/)?@?([A-Za-z][A-Za-z0-9_]{3,31})/?", v)
    return m.group(1) if m else None


def features_for(plan: str) -> list[str]:
    """Features of a plan = every feature whose minimum plan is this plan or a cheaper one."""
    rank = PLAN_ORDER.index(plan) if plan in PLAN_ORDER else len(PLAN_ORDER)
    return [k for k, f in FEATURES.items() if PLAN_ORDER.index(f["plan"]) <= rank]


DEFAULT_PLANS: dict[str, dict] = {
    "lite": {"name": "Lite", "price": 5.99, "days": 30, "features": features_for("lite"),
             "about": "All coins live: scanner, heatmaps, liquidation map, 4 charts on one screen, whales, big orders, Today, 5 alerts"},
    "pro": {"name": "Pro", "price": 9.99, "days": 30, "features": features_for("pro"),
            "about": "Everything in Lite + live gold, silver & EUR/USD, big-trader longs/shorts, Master Trader & bot signals"},
}

# USDT prices, 30 days each (set Dec 2026). The owner page and PLANS in the environment can still change them.
DEFAULT_PLANS["lite"]["price"] = 0.99
DEFAULT_PLANS["pro"]["price"] = 1.99


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


class Signer:
    def __init__(self, secret: str) -> None:
        self.key = hashlib.sha256(("flowradar-license:" + secret).encode()).digest()

    def sign(self, kind: str, data: dict) -> str:
        body = _b64(json.dumps({"k": kind, **data}, separators=(",", ":"), sort_keys=True).encode())
        sig = _b64(hmac.new(self.key, body.encode(), hashlib.sha256).digest()[:18])
        return f"FR-{body}.{sig}"

    def verify(self, token: str | None, kind: str) -> dict | None:
        if not token or not token.startswith("FR-") or "." not in token or len(token) > 2000:
            return None
        body, sig = token[3:].rsplit(".", 1)
        good = _b64(hmac.new(self.key, body.encode(), hashlib.sha256).digest()[:18])
        if not hmac.compare_digest(sig, good):
            return None
        try:
            d = json.loads(_unb64(body))
        except ValueError:
            return None
        return d if d.get("k") == kind else None


PAID_LOG_KEY = "payments_log"
PAID_LOG_MAX = 5000


@dataclass
class Access:
    tier: str  # owner | pro | lite | trial | free
    features: set[str]
    exp: int = 0  # unix seconds, 0 = no expiry
    license_id: str = ""

    def has(self, feature: str) -> bool:
        return feature in self.features

    def view(self) -> dict:
        return {"tier": self.tier, "features": sorted(self.features), "exp": self.exp, "id": self.license_id}


class Payments:
    def __init__(self, cfg: Any, session: aiohttp.ClientSession | None = None, data_dir: str | None = None,
                 fernet: Any = None) -> None:
        self.cfg = cfg
        self.session = session
        self.fernet = fernet  # encrypts the Binance API secret at rest (same key as the website accounts)
        self.path = Path(data_dir) / "business.json" if data_dir else None
        self.s: dict = {}  # settings saved from the owner page; they win over the .env values
        if self.path and self.path.exists():
            try:
                self.s = json.loads(self.path.read_text())
            except (OSError, ValueError) as e:
                log.warning("business settings unreadable (%s)", e)
        self._trial_ips: dict[str, list[float]] = {}
        self._check_cache: dict[str, tuple[float, list[dict]]] = {}
        self.paid_log: list[dict] = []  # every payment seen: kept in the database (Postgres with DATABASE_URL), also in the server log
        self._db = None
        try:
            from .tradedb import TradeDB
            if data_dir or getattr(cfg, "database_url", ""):
                self._db = TradeDB(getattr(cfg, "database_url", "") or "", Path(data_dir or ".") / "flowradar.db")
            raw = self._db.get(PAID_LOG_KEY) if self._db is not None else None
            if raw:
                self.paid_log = json.loads(raw)
        except Exception as e:  # never stop the server over the payment history
            log.warning("payment history not loaded: %s", e)
        self._apply()

    def _apply(self) -> None:
        cfg = self.cfg
        self.enabled = bool(self.s.get("enabled", cfg.payments_enabled))
        secret = cfg.license_secret or self.s.get("license_secret", "")
        if self.enabled and not secret:
            if self.path:  # owner switched it on from the website without a secret: make one and keep it
                secret = self.s["license_secret"] = secrets.token_urlsafe(32)
                self._save()
            else:
                log.error("Payments are on but LICENSE_SECRET is empty - payments are switched OFF")
                self.enabled = False
        self.signer = Signer(secret or "unused")
        self.plans = self._plans()
        for k, v in (self.s.get("plans") or {}).items():
            if k in self.plans:
                if v.get("price"):
                    self.plans[k]["price"] = round(float(v["price"]), 2)
                if v.get("days"):
                    self.plans[k]["days"] = int(v["days"])
        self.trial_days = float(self.s.get("trial_days", cfg.trial_days))
        if self.trial_days == OLD_TRIAL_DAYS and not self.s.get(TRIAL_MONTH_FLAG):
            # once: the old 3-day default (copied from .env.example or saved on the owner page) becomes the
            # one-month trial. The flag keeps any length the owner chooses later on the owner page.
            self.trial_days = self.s["trial_days"] = TRIAL_MONTH_DAYS
            self.s[TRIAL_MONTH_FLAG] = True
            self._save()
        self.free_coins = set(self.s.get("free_coins") or cfg.free_coins)

    def _save(self) -> None:
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.s))
        tmp.replace(self.path)

    # ---------- owner settings (from the website) ----------
    @property
    def contact(self) -> str:
        return self.s.get("contact") or getattr(self.cfg, "contact_email", "")

    @property
    def telegram(self) -> str:
        """The support Telegram username (no @), from the owner page or SUPPORT_TELEGRAM; empty = not set."""
        return self.s.get("telegram") or telegram_username(getattr(self.cfg, "support_telegram", "")) or ""

    @property
    def trc20(self) -> str:
        return self.s.get("trc20") or self.cfg.usdt_trc20_address

    @property
    def bep20(self) -> str:
        return self.s.get("bep20") or self.cfg.usdt_bep20_address

    def binance_keys(self) -> tuple[str, str] | None:
        k, enc = self.s.get("binance_key", ""), self.s.get("binance_secret", "")
        if not k or not enc or not self.fernet:
            return None
        try:
            return k, self.fernet.decrypt(enc.encode()).decode()
        except Exception:
            return None

    def settings_view(self) -> dict:
        bk = self.s.get("binance_key", "")
        return {
            "enabled": self.enabled, "trc20": self.trc20, "bep20": self.bep20,
            "binance_key": (bk[:4] + "…" + bk[-4:]) if bk else "", "binance_info": self.s.get("binance_info", {}),
            "plans": {k: {"price": v["price"], "days": v["days"]} for k, v in self.plans.items()},
            "trial_days": self.trial_days, "free_coins": sorted(self.free_coins), "contact": self.contact, "telegram": self.telegram,
            "saved_to_disk": bool(self.path),
            # Render's free plan wipes the disk on every restart: settings typed here must also go into its Environment
            "ephemeral_disk": bool(__import__("os").environ.get("RENDER")),
        }

    async def update_settings(self, d: dict) -> dict:
        """Validate and save the owner's business settings. Returns the new view (raises ValueError on bad input)."""
        new = dict(self.s)
        if "trc20" in d:
            a = str(d["trc20"] or "").strip()
            if a and not re.fullmatch(r"T[1-9A-HJ-NP-Za-km-z]{33}", a):
                raise ValueError("That is not a Tron (TRC20) address. It starts with T and has 34 characters.")
            new["trc20"] = a
        if "bep20" in d:
            a = str(d["bep20"] or "").strip()
            if a and not re.fullmatch(r"0x[0-9a-fA-F]{40}", a):
                raise ValueError("That is not a BNB Smart Chain (BEP20) address. It starts with 0x and has 42 characters.")
            new["bep20"] = a
        for k in ("lite", "pro"):
            pv = (d.get("plans") or {}).get(k) or {}
            if pv:
                price, days = float(pv.get("price", 0) or 0), int(pv.get("days", 0) or 0)
                if not (0.5 <= price <= 10000) or not (1 <= days <= 3660):
                    raise ValueError("Prices must be 0.5 - 10000 USDT and days 1 - 3660.")
                new.setdefault("plans", {})[k] = {"price": round(price, 2), "days": days}
        if "trial_days" in d:
            t = float(d["trial_days"])
            if not 0 <= t <= 30:
                raise ValueError("Trial days must be 0 - 30.")
            new["trial_days"] = t
        if "free_coins" in d and isinstance(d["free_coins"], list):
            new["free_coins"] = [c.upper() if c.upper().endswith("USDT") else c.upper() + "USDT" for c in d["free_coins"] if c][:10]
        if "enabled" in d:
            new["enabled"] = bool(d["enabled"])
        if "contact" in d:
            c = str(d["contact"] or "").strip()
            if c and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", c):
                raise ValueError("The contact must be an email address, like support@yoursite.com.")
            new["contact"] = c
        if "telegram" in d:
            raw = str(d["telegram"] or "").strip()
            u = telegram_username(raw)
            if raw and not u:
                raise ValueError("The Telegram must be a username like @flowradar_support or a link like t.me/flowradar_support.")
            new["telegram"] = u or ""
        if d.get("binance_remove"):
            new.pop("binance_key", None)
            new.pop("binance_secret", None)
            new.pop("binance_info", None)
        elif d.get("binance_key") and d.get("binance_secret"):
            key, sec = str(d["binance_key"]).strip(), str(d["binance_secret"]).strip()
            info = await self.test_binance(key, sec)
            if not self.fernet:
                raise ValueError("Can't store the secret safely on this server.")
            new["binance_key"], new["binance_secret"] = key, self.fernet.encrypt(sec.encode()).decode()
            new["binance_info"] = info
        self.s = new
        self._save()
        self._apply()
        return self.settings_view()

    def _binance(self, key: str, sec: str) -> Any:
        from .trading import BinanceAccount  # local import: trading imports config only
        return BinanceAccount(self.session, self.cfg.spot_trade_rest_live, key, sec, "spot")

    async def test_binance(self, key: str, sec: str) -> dict:
        """The key must be able to read deposits and must NOT be able to withdraw."""
        acc = self._binance(key, sec)
        try:
            r = await acc.request("GET", "/sapi/v1/account/apiRestrictions")
        except Exception as e:
            msg = str(e)
            if "restricted location" in msg.lower() or "451" in msg:
                raise ValueError("Binance blocks this server's location (cloud servers in the USA, like Render). "
                                 "Use a normal wallet address (blockchain check) here, or run FlowRadar on your PC / an India server.")
            raise ValueError(f"Binance did not accept this key: {msg}")
        if r.get("enableWithdrawals"):
            raise ValueError("This key can WITHDRAW money - refused. Make a new key with only 'Enable Reading' ticked.")
        try:
            await acc.request("GET", "/sapi/v1/capital/deposit/hisrec", {"coin": "USDT", "limit": 1})
        except Exception as e:
            raise ValueError(f"The key can't read your deposit history: {e}")
        return {"read_only": not (r.get("enableSpotAndMarginTrading") or r.get("enableFutures")),
                "ip_restricted": bool(r.get("ipRestrict")), "checked": int(time.time())}

    async def _binance_deposits(self, since: float) -> list[dict]:
        keys = self.binance_keys()
        if not keys:
            return []
        hit = self._check_cache.get("binance")
        if hit and time.time() - hit[0] < 10:
            return hit[1]
        rows = await self._binance(*keys).request("GET", "/sapi/v1/capital/deposit/hisrec", {
            "coin": "USDT", "startTime": int(since * 1000), "limit": 1000})
        out = []
        for r in rows or []:
            if int(r.get("status", 0)) not in (1, 6):  # 1 = success, 6 = credited (not yet withdrawable)
                continue
            net = {"TRX": "trc20", "BSC": "bep20"}.get(str(r.get("network", "")).upper(), str(r.get("network", "")).lower())
            tx = str(r.get("txId") or "")
            internal = not tx or tx.lower().startswith("off-chain") or "internal" in tx.lower()
            out.append({"hash": tx or str(r.get("id") or ""), "amount": float(r.get("amount", 0)),
                        "time": int(r.get("insertTime", 0)) / 1000, "net": net, "from": "",
                        "to": str(r.get("address") or ""), "source": "binance-internal" if internal else "binance"})
        self._check_cache["binance"] = (time.time(), out)
        return out

    def _plans(self) -> dict[str, dict]:
        plans = json.loads(json.dumps(DEFAULT_PLANS))
        raw = (self.cfg.plans_json or "").strip()
        if raw:
            try:
                custom = json.loads(raw)
                for k, v in custom.items():
                    base = plans.get(k, {"name": k.title(), "price": 9.99, "days": 30, "features": ["data"], "about": ""})
                    base.update(v)
                    plans[k] = base
            except ValueError as e:
                log.error("PLANS is not valid JSON (%s) - using the default plans", e)
        return plans

    def networks(self) -> list[dict]:
        out = []
        if self.trc20:
            out.append({"key": "trc20", "name": "USDT on Tron (TRC20)", "address": self.trc20, "fee": "low fee"})
        if self.bep20:
            out.append({"key": "bep20", "name": "USDT on BNB Smart Chain (BEP20)", "address": self.bep20, "fee": "lowest fee"})
        return out

    # ---------- access ----------
    def access(self, license_token: str | None, owner: bool = False) -> Access:
        if not self.enabled or owner:
            return Access("owner" if owner else "pro", set(ALL_FEATURES))
        d = self.signer.verify(license_token, "lic")
        now = time.time()
        if d and int(d.get("exp", 0)) > now:
            plan = d.get("plan", "")
            feats = set(d.get("f") or (ALL_FEATURES if plan == "trial" else self.plans.get(plan, {}).get("features", [])))
            if "data" in feats:
                feats.add("learn")  # licenses sold before Chart school existed carry no "learn": every Lite / Pro has it
            return Access(plan if plan in ("trial", "lite", "pro") else "pro", feats, int(d["exp"]), d.get("id", ""))
        return Access("free", set())

    def public_state(self) -> dict:
        return {
            "enabled": self.enabled, "trial_days": self.trial_days, "free_coins": sorted(self.free_coins), "contact": self.contact,
            "telegram": self.telegram,
            "plans": [{"key": k, **{x: v[x] for x in ("name", "price", "days", "features", "about")}} for k, v in self.plans.items()],
            "features": [{"key": k, **f} for k, f in FEATURES.items()],
            "networks": self.networks(),
        }

    # ---------- licenses ----------
    def issue(self, plan: str, days: float, note: str = "", extend_from: int = 0) -> tuple[str, dict]:
        start = max(time.time(), float(extend_from or 0))
        d = {"id": secrets.token_hex(6), "plan": plan, "exp": int(start + days * 86400), "iat": int(time.time())}
        if note:
            d["n"] = note[:60]
        if plan != "trial":
            d["f"] = self.plans.get(plan, {}).get("features", ["data"])
        return self.signer.sign("lic", d), d

    def _network_ok(self, ip: str, accounts: bool) -> tuple[bool, list[float]]:
        cap, window = (TRIALS_PER_NETWORK_ACCOUNTS, NETWORK_WINDOW_ACCOUNTS) if accounts else (TRIALS_PER_NETWORK, NETWORK_WINDOW)
        hits = [t for t in self._trial_ips.get(ip, []) if time.time() - t < window]
        return len(hits) < cap, hits

    def trial_available(self, ip: str, current: str | None, accounts: bool = False) -> bool:
        """One shared answer for every trial button: no trial once ANY license (trial or paid, even ended) was used
        in this browser, or too many trials came from this network (see TRIALS_PER_NETWORK)."""
        if not self.enabled or self.trial_days <= 0:
            return False
        if self.signer.verify(current, "lic"):
            return False
        return self._network_ok(ip, accounts)[0]

    def start_trial(self, ip: str, current: str | None, accounts: bool = False) -> tuple[str, dict]:
        """accounts=True: the caller already checked that this confirmed account never had a trial."""
        if not self.enabled:
            raise ValueError("Payments are off on this server - everything is already open.")
        if self.trial_days <= 0:
            raise ValueError("There is no free trial right now. Choose a plan to continue.")
        cur = self.access(current)
        if cur.tier != "free":
            raise ValueError("You already have an active plan or trial.")
        old = self.signer.verify(current, "lic")
        if old and old.get("plan") == "trial":
            raise ValueError("Your free trial has ended. Choose a plan to continue.")
        ok, hits = self._network_ok(ip, accounts)
        if not ok:
            raise ValueError("A free trial was already started from this network. Choose a plan to continue.")
        self._trial_ips[ip] = hits + [time.time()]
        return self.issue("trial", self.trial_days)

    # ---------- invoices ----------
    def create_invoice(self, plan: str, network: str, current: str | None = None, user_id: str = "") -> dict:
        if not self.enabled:
            raise ValueError("Payments are off on this server.")
        p = self.plans.get(plan)
        if not p:
            raise ValueError("Unknown plan.")
        net = next((n for n in self.networks() if n["key"] == network), None)
        if not net:
            raise ValueError("This payment network is not set up on this server.")
        # unique tail 0.0001 - 0.0999 so every invoice has its own exact amount
        tail = secrets.randbelow(999) + 1
        amount = round(float(p["price"]) + tail / 10000, 4)
        cur = self.access(current)
        now = int(time.time())
        d = {"id": secrets.token_hex(6), "plan": plan, "net": network, "addr": net["address"], "amt": f"{amount:.4f}",
             "iat": now, "exp": now + 3600, "ext": cur.exp if cur.tier in ("lite", "pro") else 0}
        if user_id:
            d["u"] = user_id  # signed into the invoice, so the paid plan lands on this account
        return {"invoice": self.signer.sign("inv", d), "plan": plan, "plan_name": p["name"], "network": network,
                "network_name": net["name"], "address": net["address"], "amount": d["amt"], "expires": d["exp"] * 1000,
                "days": p["days"]}

    def _save_paid(self) -> None:
        if self._db is None:
            return
        try:
            self._db.put(PAID_LOG_KEY, json.dumps(self.paid_log[-PAID_LOG_MAX:]))
        except Exception as e:
            log.error("could not save the payment history: %s", e)

    def note_payment_user(self, tx: str, email: str) -> None:
        """Remember which account paid (shown to the owner only)."""
        for e in self.paid_log:
            if e["tx"] == tx and e.get("email") != email:
                e["email"] = email
                self._save_paid()

    def forget_email(self, email: str) -> int:
        """A deleted account: remove its email from the payment log (the public transaction itself stays)."""
        n = 0
        for e in self.paid_log:
            if email and e.get("email") == email:
                e.pop("email", None)
                n += 1
        if n:
            self._save_paid()
        return n

    async def check_invoice(self, token: str) -> dict:
        d = self.signer.verify(token, "inv")
        if not d:
            raise ValueError("Invalid invoice.")
        now = time.time()
        # a payment that arrived before the invoice expired is accepted even if the customer checks a bit later
        if now > d["exp"] + 6 * 3600:
            raise ValueError("This invoice expired. Make a new one (don't pay an old one).")
        want = int(round(float(d["amt"]) * 10000))  # 4-decimal units
        txs: list[dict] = []
        errors = []
        if self.binance_keys():
            # Binance deposit history also sees Binance-to-Binance transfers, which never touch the blockchain
            try:
                txs += [t for t in await self._binance_deposits(d["iat"] - 60) if t["net"] == d["net"]]
            except Exception as e:
                errors.append(f"Binance: {e}")
        try:
            txs += await self._incoming(d["net"], d["addr"], d["iat"] - 60)
        except Exception as e:
            errors.append(str(e))
        if not txs and errors:
            raise RuntimeError("; ".join(errors))
        for tx in txs:
            got = int(round(tx["amount"] * 10000))
            if got == want and d["iat"] - 60 <= tx["time"] <= d["exp"] + 600:
                p = self.plans[d["plan"]]
                lic, ld = self.issue(d["plan"], float(p["days"]), note=f"tx {tx['hash'][:10]}", extend_from=int(d.get("ext") or 0))
                entry = {"time": int(now * 1000), "plan": d["plan"], "amount": d["amt"], "network": d["net"], "tx": tx["hash"],
                         "license": ld["id"], "until": ld["exp"], "from": tx.get("from", ""), "to": tx.get("to") or d["addr"],
                         "wallet": d["addr"], "source": tx.get("source", "blockchain"), "user": d.get("u", ""), "invoice": d["id"]}
                if not any(e["tx"] == tx["hash"] for e in self.paid_log):
                    self.paid_log.append(entry)
                    self._save_paid()
                    log.warning("PAYMENT received: %s USDT (%s) tx %s -> %s license %s", d["amt"], d["net"], tx["hash"], d["plan"], ld["id"])
                return {"paid": True, "license": lic, "until": ld["exp"] * 1000, "plan": d["plan"], "tx": tx["hash"],
                        "user": d.get("u", "")}
        return {"paid": False, "expires": d["exp"] * 1000}

    async def _incoming(self, net: str, addr: str, since: float) -> list[dict]:
        key = f"{net}:{addr}"
        hit = self._check_cache.get(key)
        if hit and time.time() - hit[0] < 10:  # many customers polling -> one blockchain call per 10s
            return hit[1]
        txs = await (self._tron(addr, since) if net == "trc20" else self._bsc(addr))
        self._check_cache[key] = (time.time(), txs)
        return txs

    async def _get_json(self, method: str, url: str, **kw: Any) -> Any:
        assert self.session is not None
        async with self.session.request(method, url, timeout=aiohttp.ClientTimeout(total=15), **kw) as r:
            if r.status >= 400:
                raise RuntimeError(f"{url.split('/')[2]} answered {r.status}")
            return await r.json(content_type=None)

    async def _tron(self, addr: str, since: float) -> list[dict]:
        headers = {"TRON-PRO-API-KEY": self.cfg.trongrid_api_key} if self.cfg.trongrid_api_key else {}
        url = f"{self.cfg.trongrid_url.rstrip('/')}/v1/accounts/{addr}/transactions/trc20"
        params = {"only_to": "true", "contract_address": USDT_TRC20_CONTRACT, "limit": "50",
                  "min_timestamp": str(int(since * 1000)), "order_by": "block_timestamp,desc"}
        j = await self._get_json("GET", url, params=params, headers=headers)
        out = []
        for t in j.get("data", []):
            if (t.get("to") or "") != addr or (t.get("token_info") or {}).get("address") != USDT_TRC20_CONTRACT:
                continue
            dec = int((t.get("token_info") or {}).get("decimals", 6))
            out.append({"hash": t.get("transaction_id", ""), "amount": int(t.get("value", "0")) / 10 ** dec,
                        "time": int(t.get("block_timestamp", 0)) / 1000, "from": t.get("from") or "", "to": addr, "source": "blockchain"})
        return out

    async def _bsc(self, addr: str) -> list[dict]:
        rpc = self.cfg.bsc_rpc

        async def call(method: str, params: list) -> Any:
            j = await self._get_json("POST", rpc, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
            if "error" in j:
                raise RuntimeError(f"BSC RPC: {j['error']}")
            return j["result"]

        latest = int(await call("eth_blockNumber", []), 16)
        to_topic = "0x" + "0" * 24 + addr.lower().removeprefix("0x")
        logs = await call("eth_getLogs", [{
            "fromBlock": hex(max(0, latest - self.cfg.bsc_lookback_blocks)), "toBlock": "latest",
            "address": USDT_BEP20_CONTRACT, "topics": [TRANSFER_TOPIC, None, to_topic],
        }])
        out = []
        for lg in logs:
            topics = lg.get("topics") or []
            payer = ("0x" + topics[1][-40:]) if len(topics) > 1 and isinstance(topics[1], str) else ""
            out.append({"hash": lg.get("transactionHash", ""), "amount": int(lg.get("data", "0x0"), 16) / 1e18,
                        "time": time.time(), "from": payer, "to": addr, "source": "blockchain"})  # recent blocks only -> treat as "now" (the lookback window is under an hour)
        return out
