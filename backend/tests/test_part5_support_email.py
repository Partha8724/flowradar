"""Part 5: one support address, and the retired Gmail address appears nowhere the site sends out."""
from __future__ import annotations

import json
from pathlib import Path

import aiohttp

from test_payments import cfg_on
from test_qa import _serve

GMAIL = "supportflowrader@gmail.com"
ROOT = Path(__file__).resolve().parents[2]


async def test_api_shows_the_support_address_and_never_the_gmail(tmp_path, monkeypatch):
    monkeypatch.delenv("SUPPORT_EMAIL", raising=False)
    runner, api = await _serve(cfg_on(), tmp_path)
    try:
        async with aiohttp.ClientSession() as s:
            body = await (await s.get(api + "/api/billing")).text()
            assert json.loads(body)["contact"] == "support@flowradar.dpdns.org"
            assert "gmail" not in body.lower()
    finally:
        await runner.cleanup()


def test_gmail_is_not_in_the_source_or_the_build():
    for folder in ("web/src", "web/index.html", "backend/flowradar", "web/dist"):
        p = ROOT / folder
        files = [p] if p.is_file() else [f for f in p.rglob("*") if f.is_file() and f.suffix in (".ts", ".tsx", ".py", ".html", ".js", ".css", ".json")]
        for f in files:
            assert GMAIL not in f.read_text(errors="ignore"), f"{GMAIL} found in {f}"
