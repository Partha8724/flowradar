"""Part 9: the Android app link shows the real version, size and checksum from the release, and nothing invented."""
from __future__ import annotations

import json
from types import SimpleNamespace

from flowradar.server import FlowRadar


class _Resp:
    def __init__(self, body):
        self.body = body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def raise_for_status(self):
        if self.body is None:
            raise RuntimeError("404")

    async def json(self):
        return self.body

    async def text(self):
        return json.dumps(self.body)


class _Session:
    def __init__(self, release, meta):
        self.release, self.meta = release, meta

    def get(self, url, **kw):
        return _Resp(self.release if "api.github.com" in url else self.meta)


async def _info(release, meta):
    fr = SimpleNamespace(session=_Session(release, meta))
    r = await FlowRadar.app_info_api(fr, None)  # type: ignore[arg-type]
    return json.loads(r.text)


async def test_app_info_reads_the_release_metadata():
    sha = "a" * 64
    rel = {"assets": [{"name": "FlowRadar.apk", "size": 4_500_000, "updated_at": "2026-12-16T10:00:00Z"},
                      {"name": "app.json", "browser_download_url": "https://github.com/x/app.json"}]}
    d = await _info(rel, {"version": "1.0.42", "size": 4_500_000, "sha256": sha, "signed": True, "built": "2026-12-16T10:00Z"})
    assert d["version"] == "1.0.42" and d["size"] == 4_500_000 and d["sha256"] == sha and d["signed"] is True


async def test_app_info_never_shows_a_fake_checksum_or_version():
    rel = {"assets": [{"name": "FlowRadar.apk", "size": 4_000_000, "updated_at": "x"},
                      {"name": "app.json", "browser_download_url": "https://github.com/x/app.json"}]}
    d = await _info(rel, {"version": "1.0.1", "sha256": "not-a-checksum"})
    assert d["sha256"] is None
    d = await _info(None, None)  # GitHub unreachable: nothing invented
    assert d["version"] is None and d["sha256"] is None and d["url"].endswith("FlowRadar.apk")


async def test_app_info_works_when_githubs_api_is_rate_limited():
    sha = "b" * 64
    d = await _info(None, {"version": "1.3.9", "size": 5_600_000, "sha256": sha, "signed": False, "built": "2026-12-19T10:00Z"})
    assert d["version"] == "1.3.9" and d["size"] == 5_600_000 and d["sha256"] == sha and d["signed"] is False
