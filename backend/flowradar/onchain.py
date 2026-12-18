"""Whale wallet moves on the blockchains themselves, from free public sources (no keys, no monthly cost).

    BTC         new blocks from blockchain.info (about every 10 minutes)
    ETH, USDT and USDC on Ethereum   every block from a public Ethereum node (about every 12 seconds)
    XRP         every validated ledger from the public XRP Ledger servers (every 3-4 seconds)
    USDT on Tron  Transfer events from TronGrid

A move is reported when it is worth at least ONCHAIN_MIN_USD (default $1,000,000), priced with the live Binance price.
Free sources do not say who owns a wallet: addresses show as they are, unless the owner named them (wallet labels).
The reading of each chain's data (parse_*) is separate from the downloading, so it is tested on real data shapes.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from collections import deque
from typing import Any, Callable

import aiohttp

log = logging.getLogger("flowradar.onchain")

USDT_ETH = "0xdac17f958d2ee523a2206206994597c13d831ec7"
USDC_ETH = "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"
ETH_TOKENS = {USDT_ETH: ("USDT", 6), USDC_ETH: ("USDC", 6)}
TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
USDT_TRON = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"

EXPLORER = {
    "btc": ("https://mempool.space/tx/{}", "https://mempool.space/address/{}"),
    "eth": ("https://etherscan.io/tx/{}", "https://etherscan.io/address/{}"),
    "xrp": ("https://livenet.xrpl.org/transactions/{}", "https://livenet.xrpl.org/accounts/{}"),
    "tron": ("https://tronscan.org/#/transaction/{}", "https://tronscan.org/#/address/{}"),
}

_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def b58check(payload: bytes) -> str:
    data = payload + hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]
    n = int.from_bytes(data, "big")
    out = ""
    while n:
        n, r = divmod(n, 58)
        out = _B58[r] + out
    return "1" * (len(data) - len(data.lstrip(b"\0"))) + out


def tron_address(hex_addr: str) -> str:
    """TronGrid event addresses come as 0x + 20 bytes (or 41 + 20 bytes): turn them into the usual T... address."""
    h = hex_addr.lower().removeprefix("0x")
    if len(h) == 40:
        h = "41" + h
    try:
        return b58check(bytes.fromhex(h))
    except ValueError:
        return hex_addr


def _event(chain: str, coin: str, amount: float, usd: float, frm: str, to: str, tx: str, t: float, more_from: int = 0) -> dict:
    return {"id": f"{chain}:{tx}:{to}"[:200], "chain": chain, "coin": coin, "amount": round(amount, 6), "usd": round(usd),
            "from": frm, "to": to, "from_more": more_from, "tx": tx, "time": int(t * 1000)}


# ---------------------------------------------------------------- parsers (pure functions)
def parse_btc_block(block: dict, price: float, min_usd: float) -> list[dict]:
    """blockchain.info /rawblock: values in satoshi. The amount moved = outputs that do not go back to a sending
    address (change), so a wallet paying itself is not a whale move."""
    if price <= 0:
        return []
    out: list[dict] = []
    t = float(block.get("time") or time.time())
    for tx in block.get("tx", []):
        ins = [i.get("prev_out") or {} for i in tx.get("inputs", [])]
        senders = [i.get("addr") for i in ins if i.get("addr")]
        if not senders:  # the block reward has no sender
            continue
        mine = set(senders)
        outs = [o for o in tx.get("out", []) if o.get("addr") and o.get("addr") not in mine and int(o.get("value") or 0) > 0]
        moved = sum(int(o["value"]) for o in outs) / 1e8
        if not outs or moved * price < min_usd:
            continue
        top = max(outs, key=lambda o: int(o["value"]))
        out.append(_event("btc", "BTC", moved, moved * price, senders[0], top["addr"], tx.get("hash", ""), t, len(mine) - 1))
    return out


def parse_eth_block(block: dict, logs: list[dict], eth_price: float, min_usd: float) -> list[dict]:
    """Native ETH transfers from the block's transactions (value in wei) and USDT/USDC Transfer logs."""
    out: list[dict] = []
    t = float(int(block.get("timestamp", "0x0"), 16) or time.time())
    if eth_price > 0:
        for tx in block.get("transactions", []):
            if not isinstance(tx, dict) or not tx.get("to"):
                continue
            eth = int(tx.get("value", "0x0"), 16) / 1e18
            if eth * eth_price >= min_usd:
                out.append(_event("eth", "ETH", eth, eth * eth_price, tx.get("from", ""), tx["to"], tx.get("hash", ""), t))
    for lg in logs:
        tok = ETH_TOKENS.get((lg.get("address") or "").lower())
        topics = lg.get("topics") or []
        if not tok or len(topics) < 3 or topics[0].lower() != TRANSFER:
            continue
        amount = int(lg.get("data") or "0x0", 16) / 10 ** tok[1]
        if amount >= min_usd:  # stablecoins: 1 coin = $1
            out.append(_event("eth", tok[0], amount, amount, "0x" + topics[1][-40:], "0x" + topics[2][-40:], lg.get("transactionHash", ""), t))
    return out


XRPL_EPOCH = 946684800  # XRP Ledger time counts from 2000-01-01


def parse_xrp_ledger(ledger: dict, price: float, min_usd: float) -> list[dict]:
    """Successful XRP payments (amounts in drops; other tokens on the ledger are skipped)."""
    if price <= 0:
        return []
    out: list[dict] = []
    t = XRPL_EPOCH + int(ledger.get("close_time") or 0) if ledger.get("close_time") else time.time()
    for tx in ledger.get("transactions", []):
        if not isinstance(tx, dict) or tx.get("TransactionType") != "Payment":
            continue
        meta = tx.get("metaData") or tx.get("meta") or {}
        if meta.get("TransactionResult") != "tesSUCCESS":
            continue
        amt = meta.get("delivered_amount", tx.get("Amount"))
        if not isinstance(amt, str):  # an issued token, not XRP
            continue
        xrp = int(amt) / 1e6
        if xrp * price >= min_usd and tx.get("Account") != tx.get("Destination"):
            out.append(_event("xrp", "XRP", xrp, xrp * price, tx.get("Account", ""), tx.get("Destination", ""), tx.get("hash", ""), t))
    return out


def parse_tron_events(data: list[dict], min_usd: float) -> list[dict]:
    """TronGrid contract events for USDT (6 decimals)."""
    out: list[dict] = []
    for e in data:
        r = e.get("result") or {}
        try:
            amount = int(r.get("value", "0")) / 1e6
        except (TypeError, ValueError):
            continue
        if amount < min_usd:
            continue
        out.append(_event("tron", "USDT", amount, amount, tron_address(str(r.get("from", ""))), tron_address(str(r.get("to", ""))),
                          e.get("transaction_id", ""), int(e.get("block_timestamp") or 0) / 1000 or time.time()))
    return out


# ---------------------------------------------------------------- service
class OnchainWhales:
    def __init__(self, session: aiohttp.ClientSession, price_fn: Callable[[str], float], on_event: Callable[[dict], None],
                 min_usd: float = 1_000_000, eth_rpc: str = "https://ethereum-rpc.publicnode.com",
                 xrp_rpc: str = "https://xrplcluster.com", btc_api: str = "https://blockchain.info",
                 trongrid: str = "https://api.trongrid.io", trongrid_key: str = "", db: Any = None) -> None:
        self.session, self.price, self.on_event = session, price_fn, on_event
        self.min_usd = min_usd
        self.eth_rpc, self.xrp_rpc, self.btc_api, self.trongrid, self.trongrid_key = eth_rpc, xrp_rpc, btc_api.rstrip("/"), trongrid.rstrip("/"), trongrid_key
        self.events: deque[dict] = deque(maxlen=600)
        self._seen: set[str] = set()
        self.status: dict[str, dict] = {c: {"ok": None, "error": ""} for c in ("btc", "eth", "xrp", "tron")}
        self.db = db
        self.labels: dict[str, str] = {}
        if db is not None:
            try:
                self.labels = json.loads(db.get("wallet_labels") or "{}")
                for ev in json.loads(db.get("onchain_events") or "[]"):
                    self.events.append(ev)
                    self._seen.add(ev["id"])
            except Exception as e:
                log.warning("on-chain history not loaded: %s", e)
        self._last_save = 0.0

    # ---- events
    def add(self, evs: list[dict]) -> int:
        n = 0
        for ev in sorted(evs, key=lambda e: e["time"]):
            if ev["id"] in self._seen:
                continue
            self._seen.add(ev["id"])
            self.events.append(ev)
            n += 1
            try:
                self.on_event(self.labelled(ev))
            except Exception:
                log.exception("on-chain event handler")
        if len(self._seen) > 5000:
            self._seen = {e["id"] for e in self.events}
        if n and self.db is not None and time.time() - self._last_save > 30:
            self._last_save = time.time()
            try:
                self.db.put("onchain_events", json.dumps(list(self.events)[-300:]))
            except Exception as e:
                log.warning("on-chain history not saved: %s", e)
        return n

    def labelled(self, ev: dict) -> dict:
        tx_url, addr_url = EXPLORER[ev["chain"]]
        key = (lambda a: a.lower()) if ev["chain"] == "eth" else (lambda a: a)
        return {**ev, "from_label": self.labels.get(key(ev["from"]), ""), "to_label": self.labels.get(key(ev["to"]), ""),
                "tx_url": tx_url.format(ev["tx"]), "from_url": addr_url.format(ev["from"]), "to_url": addr_url.format(ev["to"])}

    def items(self, limit: int = 200, older_than_ms: int | None = None) -> list[dict]:
        evs = [e for e in self.events if older_than_ms is None or e["time"] <= older_than_ms]
        return [self.labelled(e) for e in evs[-limit:][::-1]]

    def set_label(self, address: str, name: str) -> None:
        a = address.strip()
        if a.lower().startswith("0x"):
            a = a.lower()
        if not a or len(a) > 120:
            raise ValueError("Give a wallet address.")
        name = name.strip()[:40]
        if name:
            self.labels[a] = name
        else:
            self.labels.pop(a, None)
        if self.db is not None:
            self.db.put("wallet_labels", json.dumps(self.labels))

    # ---- downloading
    async def _get(self, url: str, **kw: Any) -> Any:
        async with self.session.get(url, timeout=aiohttp.ClientTimeout(total=30), **kw) as r:
            if r.status >= 400:
                raise RuntimeError(f"{url.split('/')[2]} answered {r.status}")
            return await r.json(content_type=None)

    async def _rpc(self, url: str, method: str, params: Any) -> Any:
        body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        async with self.session.post(url, json=body, timeout=aiohttp.ClientTimeout(total=30)) as r:
            if r.status >= 400:
                raise RuntimeError(f"{url.split('/')[2]} answered {r.status}")
            j = await r.json(content_type=None)
        if isinstance(j, dict) and j.get("error"):
            raise RuntimeError(str(j["error"])[:120])
        return j.get("result") if isinstance(j, dict) else None

    def _ok(self, chain: str) -> None:
        self.status[chain] = {"ok": int(time.time() * 1000), "error": ""}

    def _fail(self, chain: str, e: Exception) -> None:
        self.status[chain] = {**self.status[chain], "error": str(e)[:160] or type(e).__name__}
        log.info("on-chain %s: %s", chain, e)

    async def _btc(self) -> None:
        last = ""
        while True:
            try:
                head = await self._get(f"{self.btc_api}/latestblock")
                if head.get("hash") and head["hash"] != last:
                    block = await self._get(f"{self.btc_api}/rawblock/{head['hash']}")
                    self.add(parse_btc_block(block, self.price("BTCUSDT"), self.min_usd))
                    last = head["hash"]
                self._ok("btc")
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self._fail("btc", e)
            await asyncio.sleep(60)

    async def _eth(self) -> None:
        last = 0
        while True:
            try:
                head = int(await self._rpc(self.eth_rpc, "eth_blockNumber", []), 16)
                start = max(last + 1, head - 4)  # catch up at most 5 blocks (one minute)
                for n in range(start, head + 1):
                    block = await self._rpc(self.eth_rpc, "eth_getBlockByNumber", [hex(n), True]) or {}
                    logs = await self._rpc(self.eth_rpc, "eth_getLogs", [{"fromBlock": hex(n), "toBlock": hex(n),
                                                                           "address": [USDT_ETH, USDC_ETH], "topics": [TRANSFER]}]) or []
                    self.add(parse_eth_block(block, logs, self.price("ETHUSDT"), self.min_usd))
                    last = n
                self._ok("eth")
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self._fail("eth", e)
            await asyncio.sleep(12)

    async def _xrp(self) -> None:
        last = 0
        while True:
            try:
                res = await self._rpc(self.xrp_rpc, "ledger", [{"ledger_index": "validated", "transactions": True, "expand": True}])
                led = (res or {}).get("ledger") or {}
                idx = int(led.get("ledger_index") or 0)
                if idx and idx != last:
                    self.add(parse_xrp_ledger(led, self.price("XRPUSDT"), self.min_usd))
                    last = idx
                self._ok("xrp")
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self._fail("xrp", e)
            await asyncio.sleep(4)

    async def _tron(self) -> None:
        since = int(time.time() * 1000) - 60_000
        headers = {"TRON-PRO-API-KEY": self.trongrid_key} if self.trongrid_key else {}
        while True:
            try:
                url = f"{self.trongrid}/v1/contracts/{USDT_TRON}/events"
                params: dict[str, Any] = {"event_name": "Transfer", "only_confirmed": "true", "limit": 200,
                                          "min_block_timestamp": since + 1, "order_by": "block_timestamp,asc"}
                newest = since
                for _ in range(5):  # up to 1,000 transfers per round
                    j = await self._get(url, params=params, headers=headers)
                    data = j.get("data") or []
                    self.add(parse_tron_events(data, self.min_usd))
                    if data:
                        newest = max(newest, max(int(e.get("block_timestamp") or 0) for e in data))
                    fp = (j.get("meta") or {}).get("fingerprint")
                    if not fp or len(data) < 200:
                        break
                    params["fingerprint"] = fp
                    await asyncio.sleep(0.5)
                since = newest
                self._ok("tron")
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self._fail("tron", e)
            await asyncio.sleep(20)

    def tasks(self) -> list:
        return [self._btc(), self._eth(), self._xrp(), self._tron()]
