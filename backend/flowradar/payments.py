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

import aiohttp

log = logging.getLogger("flowradar.payments")

USDT_TRC20_CONTRACT = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"  # Tether USD on Tron (6 decimals)
USDT_BEP20_CONTRACT = "0x55d398326f99059ff775485246999027b3197955"  # Binance-Peg BSC-USD (18 decimals)
TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"  # keccak("Transfer(address,address,uint256)")

# Features each plan unlocks. "data" = full live crypto data, "forex" = MT5 gold/forex, "positions" = big-trader
# longs/shorts, "signals" = Master Trader / arena live signals, "alerts" = whale & signal alerts.
DEFAULT_PLANS: dict[str, dict] = {
    "lite": {"name": "Lite", "price": 5.99, "days": 30, "features": ["data", "alerts"],
             "about": "All coins live: scanner, heatmaps, whales, big orders, Today, alerts"},
    "pro": {"name": "Pro", "price": 9.99, "days": 30, "features": ["data", "alerts", "forex", "positions", "signals"],
            "about": "Everything in Lite + gold & forex, big-trader longs/shorts, Master Trader & bot signals"},
}
ALL_FEATURES = ["data", "alerts", "forex", "positions", "signals"]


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
    def __init__(self, cfg: Any, session: aiohttp.ClientSession | None = None) -> None:
        self.cfg = cfg
        self.session = session
        self.enabled = bool(cfg.payments_enabled)
        secret = cfg.license_secret
        if self.enabled and not secret:
            log.error("PAYMENTS_ENABLED=1 but LICENSE_SECRET is empty - payments are switched OFF (everyone gets full access)")
            self.enabled = False
        self.signer = Signer(secret or "unused")
        self.plans = self._plans()
        self.trial_days = float(cfg.trial_days)
        self.free_coins = set(cfg.free_coins)
        self._trial_ips: dict[str, list[float]] = {}
        self._check_cache: dict[str, tuple[float, list[dict]]] = {}
        self.paid_log: list[dict] = []  # payments seen since start (also in the server log)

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
        if self.cfg.usdt_trc20_address:
            out.append({"key": "trc20", "name": "USDT on Tron (TRC20)", "address": self.cfg.usdt_trc20_address, "fee": "low fee"})
        if self.cfg.usdt_bep20_address:
            out.append({"key": "bep20", "name": "USDT on BNB Smart Chain (BEP20)", "address": self.cfg.usdt_bep20_address, "fee": "lowest fee"})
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
            return Access(plan if plan in ("trial", "lite", "pro") else "pro", feats, int(d["exp"]), d.get("id", ""))
        return Access("free", set())

    def public_state(self) -> dict:
        return {
            "enabled": self.enabled, "trial_days": self.trial_days, "free_coins": sorted(self.free_coins),
            "plans": [{"key": k, **{x: v[x] for x in ("name", "price", "days", "features", "about")}} for k, v in self.plans.items()],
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

    def start_trial(self, ip: str, current: str | None) -> tuple[str, dict]:
        if not self.enabled:
            raise ValueError("Payments are off on this server - everything is already open.")
        cur = self.access(current)
        if cur.tier != "free":
            raise ValueError("You already have an active plan or trial.")
        old = self.signer.verify(current, "lic")
        if old and old.get("plan") == "trial":
            raise ValueError("Your free trial has ended. Choose a plan to continue.")
        hits = [t for t in self._trial_ips.get(ip, []) if time.time() - t < 30 * 86400]
        if len(hits) >= 2:
            raise ValueError("A free trial was already started from this network. Choose a plan to continue.")
        self._trial_ips[ip] = hits + [time.time()]
        return self.issue("trial", self.trial_days)

    # ---------- invoices ----------
    def create_invoice(self, plan: str, network: str, current: str | None = None) -> dict:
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
        return {"invoice": self.signer.sign("inv", d), "plan": plan, "plan_name": p["name"], "network": network,
                "network_name": net["name"], "address": net["address"], "amount": d["amt"], "expires": d["exp"] * 1000,
                "days": p["days"]}

    async def check_invoice(self, token: str) -> dict:
        d = self.signer.verify(token, "inv")
        if not d:
            raise ValueError("Invalid invoice.")
        now = time.time()
        # a payment that arrived before the invoice expired is accepted even if the customer checks a bit later
        if now > d["exp"] + 6 * 3600:
            raise ValueError("This invoice expired. Make a new one (don't pay an old one).")
        want = int(round(float(d["amt"]) * 10000))  # 4-decimal units
        txs = await self._incoming(d["net"], d["addr"], d["iat"] - 60)
        for tx in txs:
            got = int(round(tx["amount"] * 10000))
            if got == want and d["iat"] - 60 <= tx["time"] <= d["exp"] + 600:
                p = self.plans[d["plan"]]
                lic, ld = self.issue(d["plan"], float(p["days"]), note=f"tx {tx['hash'][:10]}", extend_from=int(d.get("ext") or 0))
                entry = {"time": int(now * 1000), "plan": d["plan"], "amount": d["amt"], "network": d["net"], "tx": tx["hash"],
                         "license": ld["id"], "until": ld["exp"]}
                if not any(e["tx"] == tx["hash"] for e in self.paid_log):
                    self.paid_log.append(entry)
                    log.warning("PAYMENT received: %s USDT (%s) tx %s -> %s license %s", d["amt"], d["net"], tx["hash"], d["plan"], ld["id"])
                return {"paid": True, "license": lic, "until": ld["exp"] * 1000, "plan": d["plan"], "tx": tx["hash"]}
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
                        "time": int(t.get("block_timestamp", 0)) / 1000})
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
            out.append({"hash": lg.get("transactionHash", ""), "amount": int(lg.get("data", "0x0"), 16) / 1e18,
                        "time": time.time()})  # recent blocks only -> treat as "now" (the lookback window is under an hour)
        return out
