"""Free phone link for FlowRadar running on your PC (Cloudflare Quick Tunnel - no account, no card).

  python tools/phone_link.py

* starts `cloudflared tunnel --url http://localhost:8080`
* shows the https://....trycloudflare.com address in big letters and copies it to the clipboard
* sends it to your Telegram if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are set in .env
  (the address changes every time the link restarts, so Telegram always has the newest one)
* refuses to start without APP_PASSWORD - otherwise anyone with the link could open your FlowRadar
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
URL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")


def load_env() -> dict[str, str]:
    env: dict[str, str] = {}
    f = ROOT / ".env"
    if f.is_file():
        for raw in f.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.split(" #", 1)[0].strip().strip('"').strip("'")
    env.update({k: v for k, v in os.environ.items() if k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "APP_PASSWORD", "PORT", "PUBLIC_VIEW")})
    return env


def send_telegram(token: str, chat: str, text: str) -> bool:
    try:
        data = urllib.parse.urlencode({"chat_id": chat, "text": text, "disable_web_page_preview": "true"}).encode()
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data=data, timeout=10) as r:
            return json.loads(r.read()).get("ok", False)
    except Exception as e:  # never stop the link because Telegram failed
        print(f"  (Telegram message failed: {e})")
        return False


def copy_to_clipboard(text: str) -> None:
    try:
        if os.name == "nt":
            subprocess.run("clip", input=text.encode("utf-16le"), check=False, shell=True)
    except Exception:
        pass


def banner(url: str) -> None:
    line = "=" * (len(url) + 8)
    print(f"\n{line}\n    {url}\n{line}")
    print("  Open this address on your phone or share it (copied to the clipboard).")
    print("  Keep this window AND the FlowRadar window open. Close this window to stop phone access.\n")


def main() -> int:
    env = load_env()
    public = env.get("PUBLIC_VIEW") == "1"
    if public:
        print("PUBLIC MODE: anyone with the link can VIEW FlowRadar. Trading still needs your password.")
    if not env.get("APP_PASSWORD") and not public:
        print("APP_PASSWORD is empty in .env - the phone link would let ANYONE open your FlowRadar.")
        print("Either set APP_PASSWORD=your-password, or set PUBLIC_VIEW=1 if you WANT everyone to see it.")
        print(f"Open {ROOT / '.env'} in Notepad, set APP_PASSWORD=your-password, restart FlowRadar, then try again.")
        return 1
    override = os.environ.get("CLOUDFLARED")  # for testing only
    found = shutil.which("cloudflared")
    cmd = override.split() if override else ([found] if found else [])
    if not cmd:
        print("cloudflared is not installed. Run in PowerShell:  winget install --id Cloudflare.cloudflared")
        return 1
    port = env.get("PORT", "8080")
    tg_token, tg_chat = env.get("TELEGRAM_BOT_TOKEN", ""), env.get("TELEGRAM_CHAT_ID", "")
    print("Starting the free phone link (Cloudflare)...")
    while True:
        proc = subprocess.Popen(cmd + ["tunnel", "--no-autoupdate", "--url", f"http://localhost:{port}"],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        shown = False
        assert proc.stdout is not None
        for line in proc.stdout:
            m = URL_RE.search(line)
            if m and not shown:
                shown = True
                url = m.group(0)
                banner(url)
                copy_to_clipboard(url)
                (ROOT / "phone-link.txt").write_text(url + "\n", encoding="utf-8")
                if tg_token and tg_chat:
                    if send_telegram(tg_token, tg_chat, f"📡 FlowRadar phone link:\n{url}\n(log in with your FlowRadar password)"):
                        print("  Sent to your Telegram - OK")
                else:
                    print("  Tip: set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env to get this link on Telegram automatically.")
            elif "ERR" in line and not shown:
                print("  " + line.strip())
        code = proc.wait()
        print(f"\nPhone link stopped (code {code}). Restarting in 10 seconds - a NEW address will be shown/sent...")
        time.sleep(10)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)
