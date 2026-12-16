"""Live market test of every FlowRadar bot.

Runs the real FlowRadar engine (same code as the website) against the LIVE Binance spot market for N minutes.
Every bot in the Bot Arena trades its own strategy with paper money (no account, no keys, no real orders).
Fees are counted (maker entry, taker stop). At the end it writes a full report:

    reports/live-test.md    - readable report (also shown on the GitHub Actions run page)
    reports/live-test.html  - same report as a web page
    reports/live-test.json  - every number and every trade

Usage:  python tools/live_test.py --minutes 90
Market data comes from Binance's public data mirror (data-api.binance.vision), which works from any country.
"""
from __future__ import annotations

import argparse
import asyncio
import html
import json
import logging
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import aiohttp  # noqa: E402
from aiohttp import web  # noqa: E402

from flowradar.config import Settings  # noqa: E402
from flowradar.server import build_app  # noqa: E402

PORT = 8765


def pct(x: float | None) -> str:
    return "—" if x is None else f"{x * 100:.1f}%"


def bps(x: float | None) -> str:
    return "—" if x is None else f"{x:+.1f}"


def pf_text(r: dict) -> str:
    if not r["trades"]:
        return "—"
    return "No losses yet" if r["profit_factor"] is None else str(r["profit_factor"])


def grade(r: dict) -> str:
    n, avg, wr = r["trades"], r.get("avg_bps"), r.get("win_rate")
    if n < 10:
        return "Not enough trades yet"
    if avg is None:
        return "—"
    if n >= 30 and avg > 2 and (r.get("profit_factor") if r.get("profit_factor") is not None else float("inf")) >= 1.2:
        return "Strong"
    if avg > 0:
        return "Profitable (small sample)" if n < 30 else "Profitable"
    if avg > -3:
        return "About break-even"
    return "Losing"


async def run(minutes: float, out: Path, coins: list[str]) -> dict:
    data = Path(tempfile.mkdtemp(prefix="fr-live-"))
    cfg = Settings()
    cfg.spot_rest = os.environ.get("SPOT_REST", "https://data-api.binance.vision")
    cfg.spot_ws = os.environ.get("SPOT_WS", "wss://data-stream.binance.vision")
    cfg.enable_futures = False
    cfg.bot_market = "spot"
    cfg.bot_data_dir = str(data / "bot")
    cfg.payments_enabled = False
    cfg.app_password = ""  # local test: no login
    if coins:
        cfg.popular = coins
    app = build_app(cfg)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", PORT).start()
    base = f"http://127.0.0.1:{PORT}"

    trades: dict[tuple, dict] = {}
    timeline: list[dict] = []
    start = time.time()
    end = start + minutes * 60
    arena: dict = {}
    brain: dict = {}
    scanner_n = 0
    async with aiohttp.ClientSession() as s:
        while True:
            await asyncio.sleep(30)
            try:
                async with s.get(base + "/api/arena") as r:
                    arena = await r.json()
                async with s.get(base + "/api/bot") as r:
                    b = await r.json()
                    brain = b.get("brain") or b
                async with s.get(base + "/api/scanner?market=spot") as r:
                    sc = await r.json()
                    scanner_n = len(sc.get("rows", [])) if isinstance(sc, dict) else 0
            except Exception as e:  # server still starting
                logging.warning("poll failed: %s", e)
                continue
            for k, items in (arena.get("recent") or {}).items():
                for t in items:
                    trades[(k, t["symbol"], t["opened"], t["side"])] = {"bot": k, **t}
            el = (time.time() - start) / 60
            board = arena.get("board", [])
            timeline.append({"min": round(el, 1), "bots": {r["key"]: {"trades": r["trades"], "win_rate": r["win_rate"], "pnl_bps": r["pnl_bps"]} for r in board}})
            tot = sum(r["trades"] for r in board)
            print(f"[{el:5.1f} min] coins live: {scanner_n:3d} · closed trades: {tot:4d} · " +
                  " | ".join(f"{r['name'].split()[0]} {r['trades']}t {pct(r['win_rate'])}" for r in board[:4]), flush=True)
            if time.time() >= end:
                break
    await runner.cleanup()
    return {"started": start, "minutes": minutes, "coins_live": scanner_n, "arena": arena, "brain": brain,
            "trades": sorted(trades.values(), key=lambda t: t["closed"]), "timeline": timeline, "source": cfg.spot_ws}


def report(res: dict) -> tuple[str, str]:
    a = res["arena"]
    board = a.get("board", [])
    trades = res["trades"]
    when = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(res["started"]))
    L: list[str] = []
    L.append("# FlowRadar live bot test")
    L.append("")
    L.append(f"**Live Binance spot market · {res['minutes']:.0f} minutes · started {when} · {res['coins_live']} coins watched**")
    L.append("")
    L.append(f"Every bot traded its own strategy on the live market with paper money. Fees counted: "
             f"{a.get('maker_fee_bps', 2)}bps maker entry, {a.get('fee_bps', 4)}bps taker on stops. "
             "1 bps = 0.01%. **Win rate** = trades that made money after fees. **Accuracy** = trades where price moved the predicted way.")
    L.append("")
    L.append("## Leaderboard")
    L.append("")
    L.append("| # | Bot | Style | Trades | Win rate | Accuracy | Profit (bps, total) | Avg per trade | Profit factor | Worst drop | Verdict |")
    L.append("|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|")
    for r in board:
        L.append(f"| {r['rank']} | **{r['name']}** | {r['style']} | {r['trades']} | {pct(r['win_rate'])} | {pct(r['accuracy'])} | "
                 f"{bps(r['pnl_bps'])} | {bps(r['avg_bps'])} | {pf_text(r)} | "
                 f"{r['max_dd_bps']:.1f} | {grade(r)} |")
    L.append("")
    tot = sum(r["trades"] for r in board)
    wins = sum(r["wins"] for r in board)
    L.append(f"**All bots together:** {tot} trades, {pct(wins / tot if tot else None)} win rate, "
             f"{bps(sum(r['pnl_bps'] for r in board))} bps total.")
    L.append("")
    m = a.get("master") or {}
    if m:
        need = next(iter(m.values())).get("need", "?")
        sig = [(k, v) for k, v in m.items() if v.get("decision")]
        L.append("## Master Trader at the end of the test")
        L.append("")
        L.append(f"Needs {need} of 8 analysts to agree. Checked {len(m)} coins; signals at the end: "
                 + (", ".join(f"{k.replace('USDT', '')} {v['decision']} ({v['tier']}, {max(v['long'], v['short'])}/8)" for k, v in sig[:8]) or "none (waiting for agreement)")
                 + ".")
        L.append("")
    br = res.get("brain") or {}
    if br.get("accuracy") is not None or br.get("samples"):
        L.append("## AI brain (prediction test)")
        L.append("")
        L.append(f"Predicts whether price goes up or down over the next few minutes, tested on data it had not seen. "
                 f"Accuracy: **{pct(br.get('accuracy'))}** on {br.get('accuracy_n', 0)} predictions; when confident: "
                 f"**{pct(br.get('confident_accuracy'))}** on {br.get('confident_n', 0)}. 50% = coin flip. Learned from {br.get('samples', 0)} market readings.")
        L.append("")
    L.append("## Per bot: which coins and why trades closed")
    L.append("")
    for r in board:
        mine = [t for t in trades if t["bot"] == r["key"]]
        if not mine:
            L.append(f"- **{r['name']}**: no trades closed in this test ({r['shadow']} signals tested in practice mode).")
            continue
        by: dict[str, list] = {}
        for t in mine:
            by.setdefault(t["symbol"], []).append(t["net_bps"])
        top = sorted(by.items(), key=lambda kv: -sum(kv[1]))
        reasons: dict[str, int] = {}
        for t in mine:
            reasons[t["reason"]] = reasons.get(t["reason"], 0) + 1
        worst = [f"{k.replace('USDT', '')} {sum(v):+.0f}bps" for k, v in top[-2:] if sum(v) < 0]
        L.append(f"- **{r['name']}**: best coins " + ", ".join(f"{k.replace('USDT', '')} {sum(v):+.0f}bps ({len(v)})" for k, v in top[:3] if sum(v) >= 0)
                 + (("; worst " + ", ".join(worst)) if worst else "")
                 + ". Closed by: " + ", ".join(f"{k} {v}" for k, v in sorted(reasons.items(), key=lambda kv: -kv[1])) + ".")
    L.append("")
    L.append("## Last 25 trades")
    L.append("")
    L.append("| Time (UTC) | Bot | Coin | Side | Result (bps) | Closed by | Why it entered |")
    L.append("|---|---|---|---|---:|---|---|")
    names = {r["key"]: r["name"] for r in board}
    for t in trades[-25:][::-1]:
        L.append(f"| {time.strftime('%H:%M', time.gmtime(t['closed'] / 1000))} | {names.get(t['bot'], t['bot'])} | {t['symbol'].replace('USDT', '')} | "
                 f"{t['side']} | {t['net_bps']:+.1f} | {t['reason']} | {str(t.get('why', ''))[:70].replace('|', '/')} |")
    L.append("")
    L.append("## How to read this")
    L.append("")
    L.append("- A short test is luck-heavy. Under ~30 trades per bot, the numbers can swing a lot; run longer tests before trusting a bot.")
    L.append("- A bot can have a low win rate and still make money (small losses, bigger wins), e.g. trend following.")
    L.append("- Paper trading assumes your maker orders fill at the price shown; real fills can be slightly worse.")
    L.append("- Past results do not promise future profit. This is a software test, not financial advice.")
    md = "\n".join(L)

    # html version (simple, readable)
    rows = "".join(
        f"<tr><td>{r['rank']}</td><td><b>{html.escape(r['name'])}</b><div class=s>{html.escape(r['style'])}</div></td><td>{r['trades']}</td>"
        f"<td>{pct(r['win_rate'])}</td><td>{pct(r['accuracy'])}</td><td class={'up' if r['pnl_bps'] > 0 else 'down' if r['pnl_bps'] < 0 else ''}>{bps(r['pnl_bps'])}</td>"
        f"<td>{bps(r['avg_bps'])}</td><td>{pf_text(r)}</td><td>{r['max_dd_bps']:.1f}</td><td>{grade(r)}</td></tr>"
        for r in board)
    body = md.split("## Per bot", 1)[1] if "## Per bot" in md else ""
    page = f"""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>FlowRadar live bot test</title>
<style>body{{background:#08090b;color:#eceef2;font:14px/1.55 -apple-system,Inter,system-ui,sans-serif;max-width:1100px;margin:0 auto;padding:28px}}
table{{width:100%;border-collapse:collapse;margin:14px 0;background:#0f1114;border:1px solid #1c1f25;border-radius:10px}}td,th{{padding:9px 11px;border-bottom:1px solid #1c1f25;text-align:right}}
td:nth-child(2),th:nth-child(2){{text-align:left}}th{{color:#5f6672;font-size:11px;text-transform:uppercase;letter-spacing:.07em}}.s{{color:#5f6672;font-size:12px}}
.up{{color:#1fc77e}}.down{{color:#f2495c}}pre{{white-space:pre-wrap;color:#9399a4}}h1{{font-size:24px}}p{{color:#9399a4}}</style>
<h1>FlowRadar live bot test</h1><p>Live Binance spot market · {res['minutes']:.0f} minutes · started {when} · {res['coins_live']} coins</p>
<table><tr><th>#</th><th>Bot</th><th>Trades</th><th>Win rate</th><th>Accuracy</th><th>Profit bps</th><th>Avg</th><th>Profit factor</th><th>Worst drop</th><th>Verdict</th></tr>{rows}</table>
<pre>{html.escape(body)}</pre>"""
    return md, page


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=60)
    ap.add_argument("--out", default=str(ROOT.parent / "reports"))
    ap.add_argument("--coins", default="", help="comma list, default = FlowRadar's normal coin list")
    a = ap.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    res = asyncio.run(run(a.minutes, out, [c.strip().upper() for c in a.coins.split(",") if c.strip()]))
    md, page = report(res)
    (out / "live-test.json").write_text(json.dumps(res, indent=1, default=str))
    (out / "live-test.md").write_text(md)
    (out / "live-test.html").write_text(page)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(md + "\n")
    print("\n" + md)


if __name__ == "__main__":
    main()
