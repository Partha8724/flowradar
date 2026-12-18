# Free public website on Render (no credit card)

You get a fixed address like **https://flowradar-xxxx.onrender.com** that anyone can open.
Viewing is public; trading stays owner-only (and is off by default).

## Deploy (about 10 minutes)

1. Go to **https://dashboard.render.com** and sign up with **GitHub** (button "GitHub").
2. Allow Render to see your **flowradar** repository when GitHub asks.
3. In Render click **New +** → **Blueprint**.
4. Pick **Partha8724/flowradar** → Render reads `render.yaml` from the repo.
5. It asks for **APP_PASSWORD** → type your own owner password (keep it safe) → **Apply** / **Deploy Blueprint**.
6. Wait for the build (first time ~5-10 minutes). When it says **Live**, open the `.onrender.com` address at the top.

Every time new code is pushed to GitHub, Render updates the site automatically.

## Important: Binance and Render

Render's outgoing internet address is often located as "USA", and Binance blocks the USA (HTTP 451 "restricted location").
So `render.yaml` uses Binance's official **market-data-only** servers for spot data
(`SPOT_REST=https://data-api.binance.vision`, `SPOT_WS=wss://data-stream.binance.vision:443`) and turns futures off
(`ENABLE_FUTURES=0`) because Binance futures has no data-only server. Gold is shown through **PAXG** (a gold-backed token).
Binance **trading** won't work from Render for the same reason - trade from your PC version or Oracle.

If your service was created before this change, add those three variables in Render → **Environment**.

## What the free plan means

| Free plan rule | What you'll notice |
|---|---|
| Small server (0.1 CPU, 512 MB) | FlowRadar runs lighter here: top 20 coins + BTC, ETH, XRP, SOL, BNB, DOGE, gold and silver |
| Sleeps after 15 minutes with no visitors | The first visitor after a break waits about 1 minute; charts and heatmap start fresh (Today numbers stay correct - they come from Binance) |
| Limited monthly outgoing data | Fine for you and some friends; many visitors all day can use it up (the site then pauses until next month) |

Want it awake 24/7? Create a free monitor at **https://cron-job.org** that opens
`https://YOUR-SITE.onrender.com/api/health` every 10 minutes.

## Change settings

Render → your **flowradar** service → **Environment** → edit a value → **Save, rebuild and deploy**.
Useful ones: `TOP_N` (more coins = more CPU), `PUBLIC_VIEW` (`0` = password needed to view), `MAX_CLIENTS`.

## Get told when the site breaks (free)

FlowRadar checks itself every 30 seconds: live prices still arriving, the coin list loaded, Signals price
history answering, and bursts of server or browser errors. A problem that lasts about a minute is sent to
you once, and again when it's fixed. Set any of these in Render → **Environment** (all optional):

| Setting | What to put |
|---|---|
| `OPS_TELEGRAM_CHAT_ID` | Your own chat id. Message your bot once, then open `https://api.telegram.org/bot<TELEGRAM_BOT_TOKEN>/getUpdates` and copy `chat.id`. Needs `TELEGRAM_BOT_TOKEN`. Don't use the public alerts channel. |
| `ALERT_WEBHOOK_URL` | A Discord channel webhook (Channel settings → Integrations → Webhooks → New → Copy URL) or a Slack incoming webhook. |
| `OPS_ALERT_EMAIL` | Your email. Uses the `BREVO_API_KEY` or `RESEND_API_KEY` the sign-in codes already use. |

With none set, alerts still go to the Render log as lines starting with `ALERT`.

These only work while the server runs. To hear about a site that is completely down too:

* **GitHub (already set up):** the "Uptime check" workflow opens `/healthz/deep` every 10 minutes and opens
  an issue labelled `site-down` when it fails twice in a row, then closes it when the site is back. GitHub
  emails you about new issues if you watch the repository. To pause it: Actions → Uptime check → Disable.
* **UptimeRobot or Better Stack (free account):** add an HTTP monitor for
  `https://flowradar.dpdns.org/healthz/deep`, every 5 minutes, alert by email or the app.

`/healthz/deep` answers 503 only when visitors would see no live prices or no coins. `/healthz` stays a plain
"ok" for Render, so a Binance outage never makes Render restart the server.

## Gold/forex from MT5 with Render

On your Windows PC, in `mt5_bridge\.env`:

```
SERVER_URL=wss://YOUR-SITE.onrender.com/ingest/mt5
BRIDGE_TOKEN=<copy MT5_BRIDGE_TOKEN from Render → Environment>
```

## When you outgrow the free plan

Switch the instance to **Starter** in Render (paid, never sleeps, 5x more CPU) or move to Oracle (see ORACLE.md).
