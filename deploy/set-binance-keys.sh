#!/usr/bin/env bash
# Turn on Binance trading: asks for your API keys and safety limits, saves them in .env, restarts FlowRadar.
#   bash ~/flowradar/deploy/set-binance-keys.sh
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] || cp .env.example .env

set_env() {  # replace or append in .env; safe for any characters
  local tmp; tmp="$(mktemp)"
  grep -v "^$1=" .env > "$tmp" || true
  printf '%s=%s\n' "$1" "$2" >> "$tmp"
  cat "$tmp" > .env
}
get_env() { grep "^$1=" .env 2>/dev/null | head -1 | cut -d= -f2- || true; }
ask() { local v; read -r -p "$1" v </dev/tty; printf '%s' "$v"; }
ask_secret() { local v; read -r -s -p "$1" v </dev/tty; echo >/dev/tty; printf '%s' "$v"; }

echo
echo "FlowRadar - Binance trading setup"
echo "---------------------------------"
echo "Use TEST mode first. Test keys: testnet.binance.vision (spot) and Binance 'Demo Trading' (futures)."
echo "For a REAL key: enable 'Spot & Margin Trading' (+ 'Futures' if needed), NEVER enable withdrawals,"
echo "and restrict the key to this server's IP: $(curl -fsS https://api.ipify.org 2>/dev/null || echo '?')"
echo

if [ -z "$(get_env APP_PASSWORD)" ]; then
  echo "A login password is required before trading can be turned on."
  set_env APP_PASSWORD "$(ask 'Choose a login password: ')"
fi

mode="$(ask 'Mode - type test or live [test]: ')"
mode="${mode:-test}"
if [ "$mode" = "live" ]; then
  confirm="$(ask 'LIVE uses REAL money. Type LIVE to confirm: ')"
  [ "$confirm" = "LIVE" ] || { echo "Not confirmed - staying in test mode."; mode="test"; }
fi
[ "$mode" = "live" ] && set_env TRADING_MODE live || set_env TRADING_MODE testnet

key="$(ask 'Spot API key: ')"
secret="$(ask_secret 'Spot API secret (hidden): ')"
[ -n "$key" ] && set_env BINANCE_API_KEY "$key"
[ -n "$secret" ] && set_env BINANCE_API_SECRET "$secret"

same="$(ask 'Use a different key for futures? (in test mode futures needs its own Demo Trading key) [y/N]: ')"
if [ "$same" = "y" ] || [ "$same" = "Y" ]; then
  set_env BINANCE_FUTURES_API_KEY "$(ask 'Futures API key: ')"
  set_env BINANCE_FUTURES_API_SECRET "$(ask_secret 'Futures API secret (hidden): ')"
fi

cur_max="$(get_env MAX_ORDER_USD)"; cur_lev="$(get_env MAX_LEVERAGE)"
max="$(ask "Max USDT per order [${cur_max:-100}]: ")"
[ -n "$max" ] && set_env MAX_ORDER_USD "$max"
lev="$(ask "Max futures leverage [${cur_lev:-5}]: ")"
[ -n "$lev" ] && set_env MAX_LEVERAGE "$lev"

set_env TRADING_ENABLED 1
chmod 600 .env
echo
echo "Saved. Restarting FlowRadar..."
if command -v docker >/dev/null 2>&1 && [ -f docker-compose.yml ]; then
  sudo docker compose up -d --force-recreate flowradar >/dev/null
fi
echo "Done. Open FlowRadar -> Trade. The banner shows TEST or LIVE mode."
