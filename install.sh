#!/usr/bin/env bash
set -euo pipefail

REPO_URL="${LH_REPO_URL:-https://github.com/rockszq/LightHouse_Automatic_Shutdown.git}"
INSTALL_DIR="${LH_INSTALL_DIR:-$HOME/.lighthouse_guard}"
SKIP_DEPS="${LH_SKIP_DEPS:-0}"
WITH_CRON=0
WITH_KEEPALIVE_CRON=0

usage() {
  cat <<'EOF'
Usage: install.sh [options]

Options:
  --dir PATH              Install directory, default ~/.lighthouse_guard
  --with-cron             Install hourly traffic-check cron entry
  --with-keepalive-cron   Install daily Oracle keepalive cron entry
  -h, --help              Show this help

Environment:
  LH_REPO_URL             Override repository URL
  LH_INSTALL_DIR          Same as --dir
  LH_SKIP_DEPS=1          Skip system packages and pip install
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --dir)
      INSTALL_DIR="$2"
      shift 2
      ;;
    --with-cron)
      WITH_CRON=1
      shift
      ;;
    --with-keepalive-cron)
      WITH_KEEPALIVE_CRON=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "[ERROR] unknown option: $1" >&2
      usage
      exit 1
      ;;
  esac
done

log() {
  printf '%s\n' "$*"
}

install_system_packages() {
  if [ "$SKIP_DEPS" = "1" ]; then
    log "[WARN] LH_SKIP_DEPS=1, system package installation skipped"
    return 0
  fi

  SUDO=""
  if [ "$(id -u)" -ne 0 ] && command -v sudo >/dev/null 2>&1; then
    SUDO="sudo"
  fi

  if command -v apt-get >/dev/null 2>&1; then
    ${SUDO} apt-get update -y
    ${SUDO} apt-get install -y git python3 python3-venv python3-pip curl cron
  elif command -v dnf >/dev/null 2>&1; then
    ${SUDO} dnf install -y git python3 python3-pip curl cronie
  elif command -v yum >/dev/null 2>&1; then
    ${SUDO} yum install -y git python3 python3-pip curl cronie
  else
    log "[WARN] no supported package manager found; install git, python3 and pip manually"
  fi
}

add_cron() {
  local marker="$1"
  local line="$2"

  if ! command -v crontab >/dev/null 2>&1; then
    log "[WARN] crontab not found, cron entry not installed"
    return 0
  fi
  if crontab -l 2>/dev/null | grep -Fq "$marker"; then
    log "[OK] cron entry already exists: $marker"
    return 0
  fi
  (crontab -l 2>/dev/null || true; printf '%s\n%s\n' "$marker" "$line") | crontab -
  log "[OK] cron entry installed: $marker"
}

install_system_packages

if [ -d "$INSTALL_DIR/.git" ]; then
  log "[OK] updating existing checkout at $INSTALL_DIR"
  git -C "$INSTALL_DIR" pull --ff-only
elif [ -e "$INSTALL_DIR" ]; then
  echo "[ERROR] $INSTALL_DIR exists but is not a git checkout" >&2
  exit 1
else
  mkdir -p "$(dirname "$INSTALL_DIR")"
  git clone "$REPO_URL" "$INSTALL_DIR"
fi

chmod +x "$INSTALL_DIR/install.sh" "$INSTALL_DIR/run.sh" "$INSTALL_DIR/keepalive.sh"

if [ "$SKIP_DEPS" != "1" ]; then
  log "[OK] creating Python virtual environment"
  python3 -m venv "$INSTALL_DIR/.venv"
  "$INSTALL_DIR/.venv/bin/python" -m pip install --upgrade pip
  "$INSTALL_DIR/.venv/bin/python" -m pip install -r "$INSTALL_DIR/requirements.txt"
fi

if [ ! -f "$INSTALL_DIR/config.env" ]; then
  cp "$INSTALL_DIR/config.env.example" "$INSTALL_DIR/config.env"
  chmod 600 "$INSTALL_DIR/config.env"
  log "[OK] created $INSTALL_DIR/config.env"
else
  log "[OK] kept existing $INSTALL_DIR/config.env"
fi

if [ "$WITH_CRON" = "1" ]; then
  add_cron "# lighthouse_guard_traffic" "15 * * * * \"$INSTALL_DIR/run.sh\" >> \"$INSTALL_DIR/traffic.log\" 2>&1"
fi
if [ "$WITH_KEEPALIVE_CRON" = "1" ]; then
  add_cron "# lighthouse_guard_keepalive" "17 0 * * * \"$INSTALL_DIR/keepalive.sh\" >> \"$INSTALL_DIR/keepalive.log\" 2>&1"
fi

log ""
log "[OK] installation finished: $INSTALL_DIR"
log "1. Edit config:  nano $INSTALL_DIR/config.env"
log "2. Test run:    $INSTALL_DIR/run.sh"
log "3. Keepalive:   $INSTALL_DIR/keepalive.sh"
log "4. Enable cron: $INSTALL_DIR/install.sh --with-cron --with-keepalive-cron"
