"""UPI payments with owner approval (no payment company, no gateway, no fees).

How it works
- The owner sets a UPI ID (like name@okhdfcbank) and the plan prices in rupees (owner page, or UPI_ID / UPI_NAME /
  UPI_PRICE_LITE / UPI_PRICE_PRO in the environment). Defaults: Lite 99, Pro 199.
- The buyer sees a UPI QR code (and a "Pay with a UPI app" link on phones) for the exact plan price, pays in any UPI
  app, then types the 12-digit UTR number (UPI reference) from the receipt.
- That makes a PENDING request. The owner opens the owner page, finds the payment in the bank app by UTR and amount,
  and presses Approve (the plan unlocks) or Reject (with a reason the buyer can read).
- The buyer's browser keeps a signed claim token and asks for the request's status. Once approved it gets the
  license key; if the buyer was signed in, the plan also goes on the account.

Only the UTR, plan, amount and time are kept (plus the account email when the buyer was signed in). No bank account
numbers, ever. Requests are kept in the database (Postgres with DATABASE_URL), so a server restart doesn't lose them.
"""
from __future__ import annotations

import json
import logging
import os
import re
import secrets
import time
from typing import Any

log = logging.getLogger("flowradar.upi")

SETTINGS_KEY = "upi_settings"
REQUESTS_KEY = "upi_requests"
REQUESTS_MAX = 3000
DEFAULT_PRICES = {"lite": 99, "pro": 199}
UPI_ID_RE = re.compile(r"[A-Za-z0-9._-]{2,256}@[A-Za-z][A-Za-z0-9.-]{1,63}")
UTR_RE = re.compile(r"\d{12}")
PER_IP_PER_DAY = 6  # stops someone from flooding the owner's list with made-up numbers
PENDING_MAX = 500


class UpiError(ValueError):
    pass


def _env_price(name: str, default: int) -> int:
    try:
        v = int(float(os.environ.get(name, "") or default))
        return v if 1 <= v <= 100000 else default
    except ValueError:
        return default


def clean_utr(v: Any) -> str:
    """'4123 5678 9012' or '412356789012' -> '412356789012'; '' when it isn't a 12-digit UTR."""
    s = re.sub(r"[\s-]", "", str(v or ""))
    return s if UTR_RE.fullmatch(s) else ""


class UpiPay:
    def __init__(self, payments: Any, db: Any = None) -> None:
        self.payments = payments  # the USDT Payments object: plans, days, license signing
        self.db = db  # TradeDB (get/put); None = memory only
        self.env = {
            "upi_id": os.environ.get("UPI_ID", "").strip(),
            "name": os.environ.get("UPI_NAME", "").strip()[:50],
            "prices": {"lite": _env_price("UPI_PRICE_LITE", DEFAULT_PRICES["lite"]),
                       "pro": _env_price("UPI_PRICE_PRO", DEFAULT_PRICES["pro"])},
        }
        self.s: dict = self._load(SETTINGS_KEY, {})  # saved from the owner page; wins over the environment
        self.requests: list[dict] = self._load(REQUESTS_KEY, [])
        self._ip_hits: dict[str, list[float]] = {}

    # ---------- storage ----------
    def _load(self, key: str, default: Any) -> Any:
        if self.db is None:
            return default
        try:
            raw = self.db.get(key)
            return json.loads(raw) if raw else default
        except Exception as e:  # never stop the server over this
            log.warning("UPI %s not loaded: %s", key, e)
            return default

    def _put(self, key: str, value: Any) -> None:
        if self.db is None:
            return
        try:
            self.db.put(key, json.dumps(value))
        except Exception as e:
            log.error("could not save UPI %s: %s", key, e)

    def _save_requests(self) -> None:
        self.requests = self.requests[-REQUESTS_MAX:]
        self._put(REQUESTS_KEY, self.requests)

    # ---------- settings ----------
    @property
    def upi_id(self) -> str:
        return self.s.get("upi_id", self.env["upi_id"])

    @property
    def name(self) -> str:
        return self.s.get("name", self.env["name"]) or "FlowRadar"

    def price(self, plan: str) -> int:
        return int((self.s.get("prices") or {}).get(plan) or self.env["prices"].get(plan) or 0)

    @property
    def enabled(self) -> bool:
        return bool(self.payments.enabled and self.upi_id and UPI_ID_RE.fullmatch(self.upi_id))

    def public_view(self) -> dict:
        if not self.enabled:
            return {"enabled": False}
        return {"enabled": True, "upi_id": self.upi_id, "name": self.name,
                "prices": {k: self.price(k) for k in self.payments.plans if self.price(k) > 0}}

    def settings_view(self) -> dict:
        return {"upi_id": self.upi_id, "name": self.name if (self.s.get("name") or self.env["name"]) else "",
                "prices": {k: self.price(k) for k in ("lite", "pro")}, "enabled": self.enabled,
                "payments_on": bool(self.payments.enabled), "kept": self.durable()}

    def durable(self) -> bool:
        """Will requests and settings survive a restart? Local SQLite on Render's free disk does not."""
        try:
            return bool(self.db is not None and self.db.view().get("permanent"))
        except Exception:
            return False

    def update_settings(self, d: dict) -> dict:
        new = dict(self.s)
        if "upi_id" in d:
            v = str(d["upi_id"] or "").strip()
            if v and not UPI_ID_RE.fullmatch(v):
                raise UpiError("That is not a UPI ID. It looks like yourname@okhdfcbank or 98xxxxxx10@ybl.")
            new["upi_id"] = v
        if "name" in d:
            new["name"] = re.sub(r"[^\w .&'-]", "", str(d["name"] or ""), flags=re.UNICODE).strip()[:50]
        if isinstance(d.get("prices"), dict):
            prices = dict(new.get("prices") or {})
            for k in ("lite", "pro"):
                if k in d["prices"]:
                    try:
                        v = int(float(d["prices"][k]))
                    except (TypeError, ValueError):
                        raise UpiError("Prices must be whole rupees, like 99.")
                    if not 1 <= v <= 100000:
                        raise UpiError("Prices must be 1 - 100000 rupees.")
                    prices[k] = v
            new["prices"] = prices
        self.s = new
        self._put(SETTINGS_KEY, self.s)
        return self.settings_view()

    # ---------- buyer ----------
    def create(self, plan: str, utr_raw: Any, ip: str, current_license: str | None = None,
               user_id: str = "", email: str = "") -> dict:
        if not self.enabled:
            raise UpiError("UPI payments are not set up on this server.")
        p = self.payments.plans.get(plan)
        amount = self.price(plan)
        if not p or amount <= 0:
            raise UpiError("Unknown plan.")
        utr = clean_utr(utr_raw)
        if not utr:
            raise UpiError("The UTR is the 12-digit number on your UPI receipt (also called UPI Ref No or UPI transaction ID).")
        for r in self.requests:
            if r["utr"] == utr and r["status"] in ("pending", "approved"):
                raise UpiError("This UTR was already sent. If it was yours, check its status below or contact support.")
        now = time.time()
        if len(self._ip_hits) > 10_000:
            self._ip_hits.clear()
        hits = [t for t in self._ip_hits.get(ip, []) if now - t < 86400]
        if len(hits) >= PER_IP_PER_DAY:
            raise UpiError("Too many UPI payments from this network today. Contact support if you need help.")
        if sum(1 for r in self.requests if r["status"] == "pending") >= PENDING_MAX:
            raise UpiError("Too many payments are waiting to be checked. Please try again later.")
        self._ip_hits[ip] = hits + [now]
        cur = self.payments.access(current_license)
        r = {"id": secrets.token_hex(6), "plan": plan, "amount": amount, "utr": utr, "status": "pending",
             "created": int(now), "decided": 0, "reason": "", "user": user_id, "email": email,
             "ext": cur.exp if cur.tier in ("lite", "pro") else 0, "lic": None}
        self.requests.append(r)
        self._save_requests()
        log.warning("UPI payment sent for checking: Rs %s %s UTR %s (request %s)", amount, plan, utr, r["id"])
        return {"claim": self.payments.signer.sign("upi", {"id": r["id"]}), **self.view(r)}

    def find(self, rid: str) -> dict | None:
        return next((r for r in self.requests if r["id"] == rid), None)

    def view(self, r: dict, owner: bool = False) -> dict:
        p = self.payments.plans.get(r["plan"], {})
        out = {"id": r["id"], "plan": r["plan"], "plan_name": p.get("name", r["plan"].title()), "amount": r["amount"],
               "status": r["status"], "created": r["created"] * 1000, "decided": r["decided"] * 1000, "reason": r["reason"]}
        if owner:
            out.update({"utr": r["utr"], "email": r.get("email", ""), "until": int((r.get("lic") or {}).get("exp", 0)) * 1000})
        else:
            out["utr_end"] = r["utr"][-4:]
        return out

    def status(self, claim: str) -> dict:
        d = self.payments.signer.verify(claim, "upi")
        r = self.find(d.get("id", "")) if d else None
        if not r:
            raise UpiError("This UPI payment was not found.")
        out = self.view(r)
        if r["status"] == "approved" and r.get("lic"):
            out["license"] = self.payments.signer.sign("lic", r["lic"])  # same data, same key every time
            out["until"] = int(r["lic"]["exp"]) * 1000
        return out

    # ---------- owner ----------
    def owner_list(self) -> list[dict]:
        return [self.view(r, owner=True) for r in reversed(self.requests[-1000:])]

    def decide(self, rid: str, approve: bool, reason: str = "", extend_from: int = 0) -> dict:
        r = self.find(rid)
        if not r:
            raise UpiError("Payment not found.")
        if r["status"] != "pending":
            raise UpiError(f"This payment was already {r['status']}.")
        r["decided"] = int(time.time())
        if approve:
            days = float(self.payments.plans[r["plan"]]["days"])
            _, ld = self.payments.issue(r["plan"], days, note=f"upi {r['utr'][-6:]}",
                                        extend_from=max(int(r.get("ext") or 0), int(extend_from or 0)))
            r["status"], r["lic"], r["reason"] = "approved", ld, ""
            log.warning("UPI payment approved: Rs %s %s UTR %s -> license %s", r["amount"], r["plan"], r["utr"], ld["id"])
        else:
            r["status"] = "rejected"
            r["reason"] = (str(reason or "").strip()[:160]
                           or "We could not find this payment. Check the UTR and amount, or contact support.")
            log.warning("UPI payment rejected: %s UTR %s (%s)", r["plan"], r["utr"], r["reason"])
        self._save_requests()
        return r

    def license_of(self, r: dict) -> str:
        return self.payments.signer.sign("lic", r["lic"]) if r.get("lic") else ""

    def forget_email(self, email: str) -> int:
        n = 0
        for r in self.requests:
            if email and r.get("email") == email:
                r["email"], r["user"] = "", ""
                n += 1
        if n:
            self._save_requests()
        return n
