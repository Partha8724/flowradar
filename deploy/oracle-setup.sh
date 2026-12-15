#!/usr/bin/env bash
# FlowRadar - one-command setup for an Oracle Cloud (or any Ubuntu) server.
#
#   curl -fsSL https://raw.githubusercontent.com/Partha8724/flowradar/main/deploy/oracle-setup.sh | bash
#
# Installs Docker, opens ports 80/443 in the server firewall, downloads FlowRadar,
# creates the settings with a random login password, and starts it with free HTTPS.
# Run it again any time to update.
set -euo pipefail

REPO="https://github.com/Partha8724/flowradar.git"
DIR="$HOME/flowradar"
say() { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }
ok() { printf '    \033[32m%s\033[0m\n' "$*"; }
warn() { printf '    \033[33m%s\033[0m\n' "$*"; }

say "Installing basic tools"
sudo apt-get update -qq
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq git curl ca-certificates >/dev/null
ok "git and curl ready"

if ! command -v docker >/dev/null 2>&1; then
  say "Installing Docker (takes 1-2 minutes)"
  curl -fsSL https://get.docker.com | sudo sh >/dev/null
  sudo usermod -aG docker "$USER" || true
fi
ok "Docker $(sudo docker --version | awk '{print $3}' | tr -d ,)"

say "Opening ports 80 and 443 in the server firewall"
# Oracle's Ubuntu images block everything except SSH with an iptables REJECT rule.
for port in 80 443; do
  if ! sudo iptables -C INPUT -p tcp -m state --state NEW --dport "$port" -j ACCEPT 2>/dev/null; then
    line=$(sudo iptables -L INPUT --line-numbers -n | awk '/REJECT/ {print $1; exit}')
    if [ -n "${line:-}" ]; then
      sudo iptables -I INPUT "$line" -p tcp -m state --state NEW --dport "$port" -j ACCEPT
    else
      sudo iptables -A INPUT -p tcp -m state --state NEW --dport "$port" -j ACCEPT
    fi
  fi
done
if command -v netfilter-persistent >/dev/null 2>&1; then
  sudo netfilter-persistent save >/dev/null 2>&1 || true
fi
ok "ports 80/443 open (also add them in Oracle's Security List - see deploy/ORACLE.md)"

say "Getting FlowRadar"
if [ -d "$DIR/.git" ]; then
  git -C "$DIR" pull --ff-only || warn "could not update automatically - using current copy"
else
  git clone --depth 1 "$REPO" "$DIR"
fi
cd "$DIR"
mkdir -p data

set_env() {  # set_env KEY VALUE  (replace or append in .env; safe for any characters)
  local tmp; tmp="$(mktemp)"
  grep -v "^$1=" .env > "$tmp" || true
  printf '%s=%s\n' "$1" "$2" >> "$tmp"
  cat "$tmp" > .env
}
get_env() { grep "^$1=" .env 2>/dev/null | head -1 | cut -d= -f2- || true; }
rand() { tr -dc 'A-Za-z0-9' </dev/urandom | head -c "$1"; }

say "Settings"
[ -f .env ] || cp .env.example .env
if [ -z "$(get_env APP_PASSWORD)" ]; then set_env APP_PASSWORD "$(rand 16)"; ok "created a login password"; fi
tok="$(get_env MT5_BRIDGE_TOKEN)"
if [ -z "$tok" ] || [ "$tok" = "change-me-long-random-string" ]; then set_env MT5_BRIDGE_TOKEN "$(rand 32)"; fi
IP="$(curl -fsS https://api.ipify.org || curl -fsS https://ifconfig.me || true)"
if [ -z "$(get_env SITE_ADDRESS)" ] && [ -n "$IP" ]; then
  set_env SITE_ADDRESS "$(echo "$IP" | tr . -).sslip.io"
  ok "web address: https://$(get_env SITE_ADDRESS)"
fi

say "Building and starting FlowRadar (first build on Oracle ARM takes ~5-10 minutes)"
sudo docker compose up -d --build

say "Waiting for FlowRadar to start"
for i in $(seq 1 60); do
  if curl -fsS http://127.0.0.1:8080/api/health >/dev/null 2>&1; then ok "running"; break; fi
  sleep 5
done

SITE="$(get_env SITE_ADDRESS)"
cat <<EOF

========================================================================
 FlowRadar is running.

 Open:      https://$SITE
            (the HTTPS certificate can take 1-2 minutes the first time)
 Password:  $(get_env APP_PASSWORD)

 MT5 bridge on your Windows PC - put these in mt5_bridge\\.env :
   SERVER_URL=wss://$SITE/ingest/mt5
   BRIDGE_TOKEN=$(get_env MT5_BRIDGE_TOKEN)

 Binance trading (test network first):   bash ~/flowradar/deploy/set-binance-keys.sh
 Update to the newest version:            run this same setup command again
 See logs:                                cd ~/flowradar && sudo docker compose logs -f flowradar
========================================================================
EOF
