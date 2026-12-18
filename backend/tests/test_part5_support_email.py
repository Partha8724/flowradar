"""One support address everywhere: supportflowrader@gmail.com. The retired addresses appear nowhere the site sends out."""
from __future__ import annotations

import json
from pathlib import Path

import aiohttp

from test_payments import cfg_on
from test_qa import _serve

SUPPORT = "supportflowrader@gmail.com"
RETIRED = ("support@flowradar.dpdns.org", "supportflowradar@mail.com")
ROOT = Path(__file__).resolve().parents[2]


async def test_api_shows_the_support_address(tmp_path, monkeypatch):
    monkeypatch.delenv("SUPPORT_EMAIL", raising=False)
    runner, api = await _serve(cfg_on(), tmp_path)
    try:
        async with aiohttp.ClientSession() as s:
            body = await (await s.get(api + "/api/billing")).text()
            assert json.loads(body)["contact"] == SUPPORT
            for old in RETIRED:
                assert old not in body
    finally:
        await runner.cleanup()


def test_retired_addresses_are_not_in_the_source_or_the_build():
    for folder in ("web/src", "web/index.html", "web/seo", "backend/flowradar", "web/dist"):
        p = ROOT / folder
        if not p.exists():
            continue
        files = [p] if p.is_file() else [f for f in p.rglob("*") if f.is_file() and f.suffix in (".ts", ".tsx", ".py", ".html", ".js", ".css", ".json", ".md")]
        for f in files:
            text = f.read_text(errors="ignore")
            for old in RETIRED:
                assert old not in text, f"{old} found in {f}"
