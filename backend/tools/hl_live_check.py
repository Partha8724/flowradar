"""Live check of the Hyperliquid data behind "Top traders to follow". Run from the backend folder:

    python tools/hl_live_check.py

Reads the real leaderboard and one big account (positions, stop orders, fills, profit history) through the same
code the server uses, and prints what the trader card would show. Nothing is written or traded.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import aiohttp

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from flowradar.hltraders import HLClient, TraderDesk  # noqa: E402


async def main() -> int:
    async with aiohttp.ClientSession(headers={"User-Agent": "flowradar-live-check"}) as s:
        desk = TraderDesk(HLClient(s))
        await desk.refresh_board()
        print(f"leaderboard: {len(desk.board)} accounts worth $250K+ (best 30-day profit first)")
        for b in desk.board[:5]:
            print(f"  #{b['rank']} {b['name'] or b['addr']}: account ${b['account']:,.0f}, 30d ${b['pnl_30d']:,.0f} ({b['roi_30d']:.1f}%)")
        d = await desk.detail(desk.board[0]["addr"])
        print(json.dumps({k: d[k] for k in ("addr", "account", "positions", "trades", "worst_drop_30d")}, indent=1, default=str)[:4000])
        n = await desk.check_all()
        print(f"positions read for {len(desk.watched())} accounts, {n} moves (the first read only sets the start)")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
