"""Keeps the bot's learning and arena results safe on hosts that wipe the disk (Render free plan).

1. Keep-awake: Render's free plan sleeps after 15 minutes without visitors (and the disk is wiped).
   When RENDER_EXTERNAL_URL is known, FlowRadar visits its own /api/health every 10 minutes.
2. Cloud backup (optional): with BACKUP_GITHUB_TOKEN (a GitHub token that may only edit gists), the files
   brain.json + arena.json are copied to a PRIVATE gist every 10 minutes and restored at start-up.
   No keys, accounts or payments are ever backed up.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from pathlib import Path
from typing import Any

import aiohttp

log = logging.getLogger("flowradar.backup")

FILES = ("brain.json", "arena.json")
DESC = "FlowRadar bot backup (private)"
API = "https://api.github.com"


class Backup:
    def __init__(self, session: aiohttp.ClientSession, data_dir: Path, token: str = "", gist_id: str = "",
                 self_url: str = "", every_sec: int = 600) -> None:
        self.session, self.dir, self.token, self.gist_id = session, data_dir, token.strip(), gist_id.strip()
        self.self_url = self_url.rstrip("/")
        self.every = every_sec
        self.last_ok: float | None = None
        self.last_error = ""
        self.restored = False

    @property
    def enabled(self) -> bool:
        return bool(self.token)

    def _h(self) -> dict:
        return {"Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}

    async def _find(self) -> str:
        if self.gist_id:
            return self.gist_id
        async with self.session.get(f"{API}/gists", headers=self._h(), params={"per_page": 100}, timeout=aiohttp.ClientTimeout(total=20)) as r:
            r.raise_for_status()
            for g in await r.json():
                if g.get("description") == DESC:
                    self.gist_id = g["id"]
        return self.gist_id

    async def restore(self) -> bool:
        """Copy the backed-up files into the data folder (only when the local ones are missing)."""
        if not self.enabled:
            return False
        try:
            gid = await self._find()
            if not gid:
                return False
            async with self.session.get(f"{API}/gists/{gid}", headers=self._h(), timeout=aiohttp.ClientTimeout(total=30)) as r:
                r.raise_for_status()
                g = await r.json()
            self.dir.mkdir(parents=True, exist_ok=True)
            n = 0
            for name in FILES:
                f = (g.get("files") or {}).get(name)
                if not f or (self.dir / name).exists():
                    continue
                if f.get("truncated"):
                    async with self.session.get(f["raw_url"], timeout=aiohttp.ClientTimeout(total=60)) as r:
                        r.raise_for_status()
                        text = await r.text()
                else:
                    text = f.get("content", "")
                json.loads(text)  # never restore a broken file
                (self.dir / name).write_text(text)
                n += 1
            self.restored = n > 0
            log.warning("backup: restored %d bot files from the cloud backup", n)
            return self.restored
        except Exception as e:
            self.last_error = f"restore failed: {e}"
            log.warning("backup: %s", self.last_error)
            return False

    async def save(self) -> None:
        if not self.enabled:
            return
        files = {}
        for name in FILES:
            p = self.dir / name
            if p.exists():
                files[name] = {"content": p.read_text()}
        if not files:
            return
        try:
            gid = await self._find()
            body: dict[str, Any] = {"description": DESC, "files": files}
            if gid:
                req = self.session.patch(f"{API}/gists/{gid}", headers=self._h(), json=body, timeout=aiohttp.ClientTimeout(total=60))
            else:
                req = self.session.post(f"{API}/gists", headers=self._h(), json={**body, "public": False}, timeout=aiohttp.ClientTimeout(total=60))
            async with req as r:
                r.raise_for_status()
                self.gist_id = (await r.json()).get("id", gid)
            self.last_ok, self.last_error = time.time(), ""
        except Exception as e:
            self.last_error = f"save failed: {e}"
            log.warning("backup: %s", self.last_error)

    async def run(self, before_save=None) -> None:  # type: ignore[no-untyped-def]
        while True:
            await asyncio.sleep(self.every)
            if self.self_url:
                try:  # a visit to ourselves keeps a free Render server from falling asleep
                    async with self.session.get(self.self_url + "/api/health", timeout=aiohttp.ClientTimeout(total=20)):
                        pass
                except Exception:
                    pass
            if self.enabled:
                if before_save:
                    before_save()
                await self.save()

    def view(self) -> dict:
        return {"cloud": self.enabled, "last_ok": int(self.last_ok * 1000) if self.last_ok else None, "error": self.last_error,
                "restored": self.restored, "keep_awake": bool(self.self_url)}


def from_env(session: aiohttp.ClientSession, data_dir: Path, cfg: Any) -> Backup:
    keep = cfg.keep_awake and os.environ.get("RENDER_EXTERNAL_URL", "")
    return Backup(session, data_dir, cfg.backup_github_token, cfg.backup_gist_id, keep)
