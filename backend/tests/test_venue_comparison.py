import asyncio
import json
from types import SimpleNamespace

from flowradar.server import FlowRadar, CandleFeed


def test_venue_comparison_keeps_sources_separate(monkeypatch):
    calls = []

    async def history(self, symbol, interval, *, limit):
        calls.append(self.backups)
        return [[60000, 1, 2, 1, 2, 3, 4, -1]]

    monkeypatch.setattr(CandleFeed, "klines", history)

    async def run():
        app = SimpleNamespace(collectors={"spot": SimpleNamespace(flows={"BTCUSDT": True})},
                              _access=lambda req: SimpleNamespace(has=lambda key: True),
                              session=None, _venue_limit=asyncio.Semaphore(1), _backup_charts={})
        for venue in ("okx", "gate", "okx"):
            req = SimpleNamespace(match_info={"symbol": "BTCUSDT", "market": "spot"}, query={"venue": venue})
            response = await FlowRadar.klines_api(app, req)
            payload = json.loads(response.text)
            assert payload["source"] == venue
            assert payload["candles"] == [[60, 1, 2, 1, 2, 4, -1]]

    asyncio.run(run())
    assert calls == [("okx",), ("gate",)]
