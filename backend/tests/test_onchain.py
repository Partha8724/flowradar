"""Whale wallet moves: each chain's data shape, change outputs, tokens, failed payments, labels, history, and who sees what."""
import json
import time

import aiohttp

from flowradar.onchain import (OnchainWhales, TRANSFER, USDC_ETH, USDT_ETH, parse_btc_block, parse_eth_block,
                               parse_tron_events, parse_xrp_ledger, tron_address)
from flowradar.server import FR_KEY, build_app
from flowradar.tradedb import TradeDB

from test_payments import cfg_on


def test_tron_address():
    assert tron_address("0xa614f803b6fd780986a42c78ec9c7f77e6ded13c") == "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"  # the USDT contract


def test_btc_block_skips_change_and_block_reward():
    block = {"time": 1_797_000_000, "tx": [
        {"hash": "reward", "inputs": [{}], "out": [{"addr": "bc1miner", "value": 312_500_000}]},
        # 30 BTC to someone, 5 BTC change back to the sender
        {"hash": "big", "inputs": [{"prev_out": {"addr": "bc1whale", "value": 3_500_100_000}}],
         "out": [{"addr": "bc1exchange", "value": 3_000_000_000}, {"addr": "bc1whale", "value": 500_000_000}]},
        # a wallet sending 100 BTC to itself is not a move
        {"hash": "self", "inputs": [{"prev_out": {"addr": "bc1self", "value": 10_000_000_000}}], "out": [{"addr": "bc1self", "value": 9_999_000_000}]},
        {"hash": "small", "inputs": [{"prev_out": {"addr": "bc1a", "value": 100_000_000}}], "out": [{"addr": "bc1b", "value": 99_000_000}]},
    ]}
    evs = parse_btc_block(block, price=50_000, min_usd=1_000_000)
    assert [(e["tx"], e["amount"], e["usd"], e["from"], e["to"]) for e in evs] == [("big", 30.0, 1_500_000, "bc1whale", "bc1exchange")]
    assert parse_btc_block(block, price=0, min_usd=1) == []  # no price, no guess


def test_eth_block_native_and_stablecoins():
    block = {"timestamp": hex(1_797_000_000), "transactions": [
        {"hash": "0xe1", "from": "0xaaa", "to": "0xbbb", "value": hex(600 * 10**18)},
        {"hash": "0xe2", "from": "0xaaa", "to": "0xccc", "value": hex(1 * 10**18)},
        {"hash": "0xe3", "from": "0xaaa", "to": None, "value": hex(900 * 10**18)},  # contract creation
    ]}
    pad = lambda a: "0x" + "0" * 24 + a  # noqa: E731
    logs = [
        {"address": USDT_ETH, "topics": [TRANSFER, pad("11" * 20), pad("22" * 20)], "data": hex(5_000_000 * 10**6), "transactionHash": "0xt1"},
        {"address": USDC_ETH, "topics": [TRANSFER, pad("33" * 20), pad("44" * 20)], "data": hex(200_000 * 10**6), "transactionHash": "0xt2"},
        {"address": "0xdeadbeef", "topics": [TRANSFER, pad("55" * 20), pad("66" * 20)], "data": hex(10**30), "transactionHash": "0xt3"},
    ]
    evs = parse_eth_block(block, logs, eth_price=3_000, min_usd=1_000_000)
    assert [(e["coin"], e["amount"], e["from"], e["to"]) for e in evs] == [
        ("ETH", 600.0, "0xaaa", "0xbbb"), ("USDT", 5_000_000.0, "0x" + "11" * 20, "0x" + "22" * 20)]


def test_xrp_ledger_payments_only():
    ok = {"TransactionResult": "tesSUCCESS"}
    ledger = {"close_time": 850_000_000, "transactions": [
        {"TransactionType": "Payment", "Account": "rWhale", "Destination": "rExchange", "Amount": "2000000000000", "hash": "X1", "metaData": {**ok, "delivered_amount": "2000000000000"}},
        {"TransactionType": "Payment", "Account": "rA", "Destination": "rB", "Amount": "5000000000000", "hash": "X2", "metaData": {"TransactionResult": "tecPATH_DRY"}},
        {"TransactionType": "Payment", "Account": "rA", "Destination": "rB", "Amount": {"currency": "USD", "value": "9e9"}, "hash": "X3", "metaData": ok},
        {"TransactionType": "OfferCreate", "Account": "rA", "hash": "X4", "metaData": ok},
    ]}
    evs = parse_xrp_ledger(ledger, price=0.6, min_usd=1_000_000)
    assert [(e["tx"], e["amount"], e["usd"]) for e in evs] == [("X1", 2_000_000.0, 1_200_000)]
    assert evs[0]["time"] == (946684800 + 850_000_000) * 1000


def test_tron_usdt_events():
    data = [{"transaction_id": "tt1", "block_timestamp": 1_797_000_000_000, "result": {"from": "0xa614f803b6fd780986a42c78ec9c7f77e6ded13c", "to": "0x" + "11" * 20, "value": str(3_000_000 * 10**6)}},
            {"transaction_id": "tt2", "block_timestamp": 1_797_000_000_000, "result": {"from": "0x" + "22" * 20, "to": "0x" + "33" * 20, "value": "5000000"}}]
    evs = parse_tron_events(data, min_usd=1_000_000)
    assert len(evs) == 1 and evs[0]["from"] == "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t" and evs[0]["to"].startswith("T") and evs[0]["usd"] == 3_000_000


def test_service_dedupes_labels_and_keeps_history(tmp_path):
    db = TradeDB("", tmp_path / "x.db")
    got = []
    oc = OnchainWhales(None, lambda s: 0, got.append, db=db)
    ev = {"id": "eth:0xt1:0xbbb", "chain": "eth", "coin": "USDT", "amount": 5e6, "usd": 5e6, "from": "0xAAA", "to": "0xbbb",
          "from_more": 0, "tx": "0xt1", "time": int(time.time() * 1000)}
    oc.set_label("0xAAA", "Big exchange")
    assert oc.add([ev, ev]) == 1 and len(got) == 1
    assert got[0]["from_label"] == "Big exchange" and got[0]["tx_url"] == "https://etherscan.io/tx/0xt1"
    oc._last_save = 0
    oc.add([{**ev, "id": "eth:0xt2:0xbbb", "tx": "0xt2"}])
    again = OnchainWhales(None, lambda s: 0, lambda e: None, db=db)  # a restart keeps names and recent moves
    assert again.labels == {"0xaaa": "Big exchange"} and {e["tx"] for e in again.events} == {"0xt1", "0xt2"}


async def test_api_live_for_paid_delayed_for_free(tmp_path):
    c = cfg_on()
    c.enable_spot = c.enable_futures = False
    c.web_dist = str(tmp_path)
    c.bot_data_dir = str(tmp_path / "bot")
    app = build_app(c)
    runner = aiohttp.web.AppRunner(app)
    await runner.setup()
    fr = app[FR_KEY]
    fr.onchain = OnchainWhales(None, lambda s: 0, lambda e: None)  # after start-up, which would set its own
    now = int(time.time() * 1000)
    base = {"chain": "btc", "coin": "BTC", "amount": 40.0, "usd": 2e6, "from": "bc1a", "to": "bc1b", "from_more": 0}
    fr.onchain.add([{**base, "id": "new", "tx": "new", "time": now}, {**base, "id": "old", "tx": "old", "time": now - 20 * 60_000}])
    site = aiohttp.web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    url = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
    try:
        async with aiohttp.ClientSession() as s:
            j = await (await s.get(url + "/api/onchain")).json()
            assert j["live"] is False and [e["tx"] for e in j["items"]] == ["old"]  # free: only moves 15+ minutes old
            lic, _ = fr.payments.issue("lite", 30)
            j = await (await s.get(url + "/api/onchain", headers={"X-FR-License": lic})).json()
            assert j["live"] is True and [e["tx"] for e in j["items"]] == ["new", "old"]
            assert (await s.post(url + "/api/onchain/labels", json={"address": "bc1a", "name": "x"})).status == 403  # owner only
    finally:
        await runner.cleanup()
