#!/usr/bin/env bash
set -euo pipefail

REPO_URL="${LH_REPO_URL:-https://github.com/rockszq/LightHouse_Automatic_Shutdown.git}"
INSTALL_DIR="${LH_INSTALL_DIR:-$HOME/.oracle_keepalive}"
SKIP_PACKAGES="${LH_SKIP_PACKAGES:-0}"
SKIP_SCHEDULER="${LH_SKIP_SCHEDULER:-0}"
SERVICE="lh-oracle-keepalive"
CRON_MARKER="# lh_oracle_keepalive"
ACTION="install"

usage() {
  cat <<'EOF'
Usage: install_oracle_keepalive.sh [install|status|uninstall] [options]

Options:
  --dir PATH     Install directory, default ~/.oracle_keepalive
  -h, --help     Show this help

Environment (for testing):
  LH_REPO_URL           Override repository URL
  LH_INSTALL_DIR        Same as --dir
  LH_SKIP_PACKAGES=1    Skip apt/dnf/yum installation
  LH_SKIP_SCHEDULER=1   Do not register systemd timer or cron
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    install|status|uninstall)
      ACTION="$1"
      shift
      ;;
    --dir)
      INSTALL_DIR="$2"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "[ERROR] unknown argument: $1" >&2
      usage
      exit 1
      ;;
  esac
done

log() {
  printf '%s\n' "$*"
}

run_root() {
  if [ "$(id -u)" -eq 0 ]; then
    "$@"
  elif command -v sudo >/dev/null 2>&1; then
    sudo "$@"
  else
    echo "[ERROR] root or sudo is required for system packages and scheduler" >&2
    exit 1
  fi
}

install_packages() {
  if [ "$SKIP_PACKAGES" = "1" ]; then
    log "[WARN] LH_SKIP_PACKAGES=1, package installation skipped"
    return 0
  fi
  if command -v git >/dev/null 2>&1 && command -v python3 >/dev/null 2>&1; then
    return 0
  fi
  if command -v apt-get >/dev/null 2>&1; then
    run_root apt-get update -y
    run_root apt-get install -y git python3
  elif command -v dnf >/dev/null 2>&1; then
    run_root dnf install -y git python3
  elif command -v yum >/dev/null 2>&1; then
    run_root yum install -y git python3
  else
    echo "[ERROR] no supported package manager; install git and python3 manually" >&2
    exit 1
  fi
}

write_systemd_units() {
  UNIT_DIR="$INSTALL_DIR/.units"
  mkdir -p "$UNIT_DIR"
  run_root mkdir -p /etc/systemd/system
  printf '%s\n' \
    "[Unit]" \
    "Description=Oracle Always Free local keepalive" \
    "After=network-online.target" \
    "Wants=network-online.target" \
    "" \
    "[Service]" \
    "Type=oneshot" \
    "WorkingDirectory=$INSTALL_DIR" \
    "ExecStart=$INSTALL_DIR/keepalive-local.sh" \
    "Nice=19" \
    "" > "$UNIT_DIR/$SERVICE.service"
  printf '%s\n' \
    "[Unit]" \
    "Description=Daily Oracle keepalive pulse" \
    "" \
    "[Timer]" \
    "OnCalendar=*-*-* 03:17:00" \
    "Persistent=true" \
    "RandomizedDelaySec=300" \
    "Unit=$SERVICE.service" \
    "" \
    "[Install]" \
    "WantedBy=timers.target" \
    "" > "$UNIT_DIR/$SERVICE.timer"
  run_root cp "$UNIT_DIR/$SERVICE.service" "/etc/systemd/system/$SERVICE.service"
  run_root cp "$UNIT_DIR/$SERVICE.timer" "/etc/systemd/system/$SERVICE.timer"
  run_root systemctl daemon-reload
  run_root systemctl enable --now "$SERVICE.timer"
  log "[OK] systemd timer enabled: $SERVICE.timer (daily 03:17, missed runs catch up)"
}

install_cron() {
  if ! command -v crontab >/dev/null 2>&1; then
    log "[WARN] crontab not found; schedule not installed"
    return 0
  fi
  if crontab -l 2>/dev/null | grep -Fq "$CRON_MARKER"; then
    log "[OK] cron entry already exists: $CRON_MARKER"
    return 0
  fi
  (
    crontab -l 2>/dev/null || true
    printf '%s\n' "$CRON_MARKER"
    printf '17 3 * * * nice -n 19 "%s/keepalive-local.sh" >> "%s/keepalive.log" 2>&1\n' "$INSTALL_DIR" "$INSTALL_DIR"
  ) | crontab -
  log "[OK] cron entry installed: daily 03:17"
}

do_install() {
  install_packages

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

  chmod +x "$INSTALL_DIR/install_oracle_keepalive.sh" \
    "$INSTALL_DIR/keepalive-local.sh" \
    "$INSTALL_DIR/oracle_keepalive.py"

  if [ ! -f "$INSTALL_DIR/config.env" ]; then
    cp "$INSTALL_DIR/config.env.example" "$INSTALL_DIR/config.env"
    chmod 600 "$INSTALL_DIR/config.env"
    log "[OK] created $INSTALL_DIR/config.env"
  else
    log "[OK] kept existing $INSTALL_DIR/config.env"
  fi
  if ! grep -q '^ORACLE_LOCAL=' "$INSTALL_DIR/config.env"; then
    printf '%s\n' 'ORACLE_LOCAL=1' >> "$INSTALL_DIR/config.env"
  fi

  PYTHON_BIN="$(command -v python3)"
  "$PYTHON_BIN" "$INSTALL_DIR/oracle_keepalive.py" --status

  if [ "$SKIP_SCHEDULER" = "1" ]; then
    log "[WARN] LH_SKIP_SCHEDULER=1, systemd timer and cron skipped"
  elif [ "$(id -u)" -eq 0 ] && command -v systemctl >/dev/null 2>&1 \
    && systemctl is-system-running >/dev/null 2>&1; then
    write_systemd_units
  else
    install_cron
  fi

  log ""
  log "[OK] Oracle keepalive installed: $INSTALL_DIR"
  log "Test:     $INSTALL_DIR/keepalive-local.sh --status"
  log "Status:   curl -fsSL https://raw.githubusercontent.com/rockszq/LightHouse_Automatic_Shutdown/main/install_oracle_keepalive.sh | bash -s -- status"
  log "Uninstall: curl -fsSL https://raw.githubusercontent.com/rockszq/LightHouse_Automatic_Shutdown/main/install_oracle_keepalive.sh | bash -s -- uninstall"
}

do_status() {
  if [ "$SKIP_SCHEDULER" = "1" ]; then
    log "[WARN] LH_SKIP_SCHEDULER=1, scheduler status skipped"
    return 0
  fi
  if command -v systemctl >/dev/null 2>&1 && systemctl status "$SERVICE.timer" --no-pager >/dev/null 2>&1; then
    systemctl status "$SERVICE.timer" --no-pager || true
    systemctl list-timers "$SERVICE.timer" --no-pager || true
  elif command -v crontab >/dev/null 2>&1; then
    crontab -l 2>/dev/null | grep -F "$CRON_MARKER" || log "[WARN] no cron entry found"
  else
    log "[WARN] no supported scheduler found"
  fi
  if [ -f "$INSTALL_DIR/keepalive.log" ]; then
    log "[OK] last log lines:"
    tail -n 20 "$INSTALL_DIR/keepalive.log"
  fi
}

do_uninstall() {
  if [ "$SKIP_SCHEDULER" = "1" ]; then
    log "[WARN] LH_SKIP_SCHEDULER=1, scheduler removal skipped"
    return 0
  fi
  if command -v systemctl >/dev/null 2>&1 && systemctl status "$SERVICE.timer" --no-pager >/dev/null 2>&1; then
    run_root systemctl disable --now "$SERVICE.timer"
    run_root rm -f "/etc/systemd/system/$SERVICE.service" "/etc/systemd/system/$SERVICE.timer"
    run_root systemctl daemon-reload
    log "[OK] systemd timer removed"
  fi
  if command -v crontab >/dev/null 2>&1 && crontab -l 2>/dev/null | grep -Fq "$CRON_MARKER"; then
    CRON_TMP="$INSTALL_DIR/.crontab.tmp"
    crontab -l 2>/dev/null | grep -v -F "$CRON_MARKER" | grep -v 'keepalive-local.sh' > "$CRON_TMP" || true
    crontab "$CRON_TMP"
    rm -f "$CRON_TMP"
    log "[OK] cron entry removed"
  fi
  log "[OK] config and checkout kept at $INSTALL_DIR"
}

case "$ACTION" in
  install) do_install ;;
  status) do_status ;;
  uninstall) do_uninstall ;;
esac
