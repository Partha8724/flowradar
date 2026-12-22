#!/usr/bin/env bash
# FlowRadar - update a server that already runs it (AWS, Oracle, any Linux):
#
#   curl -fsSL https://raw.githubusercontent.com/Partha8724/flowradar/main/deploy/update.sh | bash
#
# Finds the running FlowRadar, downloads the newest version, builds it, and only then restarts it. If a step fails, the
# version that is running now keeps running. Never changes or prints .env, and never deletes data.
main() {
  set -euo pipefail
  say() { printf '\n==> %s\n' "$*"; }
  stop() { printf '\nSTOPPED: %s\nNothing was restarted. The site still runs the version it had.\n' "$*"; exit 1; }
  local S=""; [ "$(id -u)" = 0 ] || S="sudo"
  local dir="" kind="" unit="" id=""

  say "Looking for FlowRadar on this server"
  if command -v docker >/dev/null 2>&1; then
    id="$($S docker ps --format '{{.ID}} {{.Names}} {{.Image}}' 2>/dev/null | grep -i flowradar | grep -vi caddy | awk 'NR==1{print $1}' || true)"
    if [ -n "$id" ]; then
      dir="$($S docker inspect -f '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' "$id")"
      [ -n "$dir" ] && [ "$dir" != "<no value>" ] || stop "FlowRadar runs in Docker, but was not started with docker compose. Send a photo of this screen to Claude."
      kind=docker
    fi
  fi
  if [ -z "$kind" ] && command -v systemctl >/dev/null 2>&1; then
    unit="$(systemctl list-units --type=service --state=running --no-legend --plain 2>/dev/null | awk '{print $1}' | grep -i flowradar | head -1 || true)"
    if [ -n "$unit" ]; then
      dir="$(systemctl show -p WorkingDirectory --value "$unit")"
      kind=service
    fi
  fi
  if [ -z "$kind" ]; then
    ps -eo user,pid,args | grep -i '[f]lowradar' | cut -c1-120 || true
    stop "FlowRadar was not found as a Docker app or a service here. Is this the right server? Send a photo of this screen to Claude."
  fi

  local top owner
  top="$dir"
  while [ "$top" != / ] && ! $S test -e "$top/.git"; do top="$(dirname "$top")"; done
  [ "$top" != / ] || stop "$dir was copied here without git, so it can't download updates. Send a photo of this screen to Claude."
  dir="$top"
  owner="$($S stat -c %U "$dir")"
  as() { if [ "$(id -un)" = "$owner" ]; then "$@"; else $S -H -u "$owner" "$@"; fi; }
  [ -n "$S" ] || as() { if [ "$owner" = root ]; then "$@"; else runuser -u "$owner" -- "$@"; fi; }
  echo "Found in $dir ($kind)"

  say "Downloading the newest version"
  echo "Now:    $(as git -C "$dir" log -1 --format='%h %s')"
  as git -C "$dir" fetch -q origin main || stop "GitHub could not be reached."
  as git -C "$dir" merge --ff-only -q FETCH_HEAD || stop "Some FlowRadar files were changed on this server, so the update can't go on top of them."
  echo "Newest: $(as git -C "$dir" log -1 --format='%h %s')"

  say "Building (5 to 10 minutes on a small server, please wait)"
  if [ "$kind" = docker ]; then
    local free; free="$(df -Pm "$dir" | awk 'NR==2{print $4}')"
    [ "$free" -ge 2000 ] || stop "Only $free MB of disk space is left. At least 2000 MB is needed to build."
    (cd "$dir" && $S docker compose build flowradar) || stop "The build did not finish."
    (cd "$dir" && $S docker compose up -d flowradar)
  else
    local py; py="$(systemctl show -p ExecStart --value "$unit" | sed -n 's/.*path=\([^ ;]*\).*/\1/p')"
    command -v npm >/dev/null 2>&1 || stop "Node.js is missing, so the web pages can't be built."
    [ ! -d "$dir/web/dist" ] || as cp -a "$dir/web/dist/." "$dir/web/dist.old/" 2>/dev/null || { as mkdir -p "$dir/web/dist.old" && as cp -a "$dir/web/dist/." "$dir/web/dist.old/"; }
    if ! (cd "$dir/web" && as npm ci --no-audit --no-fund && as npm run build); then
      [ ! -d "$dir/web/dist.old" ] || { as mkdir -p "$dir/web/dist"; as cp -a "$dir/web/dist.old/." "$dir/web/dist/"; }
      stop "The web pages could not be built."
    fi
    case "$py" in *python*) as "$py" -m pip install -q -r "$dir/backend/requirements.txt" || stop "A Python package could not be installed." ;; esac
    $S systemctl restart "$unit"
  fi

  say "Waiting for FlowRadar to start"
  local port n=0; port="${PORT:-8080}"
  until curl -fsS "http://127.0.0.1:$port/api/health" >/dev/null 2>&1; do
    n=$((n + 1))
    if [ "$n" -ge 36 ]; then
      printf '\nThe new version is installed, but did not answer on port %s within 3 minutes. Send a photo of this screen to Claude.\n' "$port"
      exit 1
    fi
    sleep 5
  done
  printf '\nDONE. The newest FlowRadar is running. Open https://flowradar.dpdns.org/#/learn\n'
}
main "$@" </dev/null
