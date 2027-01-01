import unittest
from types import SimpleNamespace
import json
from flowradar.memes import clean, pool, swap, MemeFeed

class Tests(unittest.IsolatedAsyncioTestCase):
    def test_swap_direction(self):
        a = dict(kind="buy", price_to_in_usd="0.001", price_from_in_usd="140",
                 volume_in_usd="500000", block_timestamp="2026-12-30T00:00:00Z", tx_hash="example")
        row = {"id":"1", "attributes":a}
        self.assertEqual(clean([row,row,{}],swap)[0]["price"],0.001)
        a["kind"]="sell"
        self.assertEqual(swap(row)["price"],140)
        a["volume_in_usd"]="NaN"
        self.assertIsNone(swap(row))

    def test_no_invented_cap(self):
        row = {"attributes":{"address":"A"*44,"name":"TEST / SOL","fdv_usd":"1000000"},
               "relationships":{"dex":{"data":{"id":"pump-fun"}},"base_token":{"data":{"id":"solana_"+"B"*44}}}}
        self.assertIsNone(pool(row)["cap"])
        self.assertEqual(pool(row)["fdv"],1000000)
        row["relationships"]["dex"]["data"]["id"]="other"
        self.assertIsNone(pool(row))

    async def test_chart_without_tape(self):
        feed = MemeFeed(None)
        async def fake(path, ttl):
            if "ohlcv" in path:
                return {"attributes":{"ohlcv_list":[[120,2,3,1,2,8],[60,1,2,1,2,9],[60,1,2,1,2,9]]}},10
        feed.fetch=fake
        data=json.loads((await feed.handle(SimpleNamespace(query={"pool":"A"*44}))).text)
        self.assertEqual([b[0] for b in data["bars"]],[60,120])
        self.assertIsNone(data["tape"])

    async def test_public_provider_contract(self):
        import os
        if os.getenv("GITHUB_HEAD_REF") != "feature/meme-spot-board" and not os.getenv("TEST_MEME_FEED"):
            self.skipTest("Optional live feed test")
        import aiohttp
        async with aiohttp.ClientSession() as session:
            feed = MemeFeed(session)
            board=json.loads((await feed.handle(SimpleNamespace(query={}))).text)
            pools=board.get("pools",[])
            self.assertEqual(set(p["dex"] for p in pools),{"Pump.fun","PumpSwap"})
            sample=max(pools,key=lambda p:p["volume"] or 0)
            data=json.loads((await feed.handle(SimpleNamespace(query={"pool":sample["id"]}))).text)
            self.assertTrue(data["bars"], f"No candles. Tape fetched {data['tape']}, chart fetched {data['chart']}, swaps {len(data['trades'])}")
            self.assertTrue(data["trades"], "No swaps")

    async def test_same_pool_shares_request(self):
        import asyncio
        class Response:
            calls=0
            def get(self,*args,**kwargs):
                self.calls+=1
                return self
            async def __aenter__(self):
                await asyncio.sleep(0)
                return self
            async def __aexit__(self,*args):
                pass
            def raise_for_status(self):
                pass
            async def json(self):
                return {"data":[]}
        session=Response()
        feed=MemeFeed(session)
        results=await asyncio.gather(*(feed.fetch("/new_pools",60) for _ in range(10)))
        self.assertEqual(session.calls,1)
        self.assertTrue(all(x==results[0] and x is not None for x in results))

    async def test_candles_from_swaps(self):
        feed=MemeFeed(None)
        async def fake(path,ttl):
            if path.endswith("/trades"):
                return [dict(id=str(i),attributes=dict(kind="buy",block_timestamp=f"2026-11-30T00:00:0{i}Z",
                        tx_hash="example",price_to_in_usd=p,volume_in_usd=10))
                        for i,p in [(3,4),(2,7),(1,2)]],123
        feed.fetch=fake
        data=json.loads((await feed.handle(SimpleNamespace(query={"pool":"A"*44}))).text)
        self.assertTrue(data["derived"])
        self.assertEqual(data["bars"][0][1:],[2,7,2,4])
