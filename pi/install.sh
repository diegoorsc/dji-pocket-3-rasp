#!/usr/bin/env bash
# Phase 9: one-time setup on the Raspberry Pi — installs system deps and
# the three systemd units (video capture, gimbal control, status UI), each
# independent/restart-on-failure per docs/ARCHITECTURE.md §5.
#
# Does NOT install the NDI SDK (proprietary, manual download) or build an
# NDI-enabled ffmpeg/GStreamer — see pi/video/README.md for that one-time
# step. Safe to re-run.
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "Run as root: sudo pi/install.sh" >&2
  exit 1
fi

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SERVICE_USER="${SERVICE_USER:-pi}"

echo "== Installing apt dependencies =="
apt-get update
apt-get install -y v4l-utils ffmpeg gstreamer1.0-tools gstreamer1.0-plugins-base gstreamer1.0-plugins-good python3

echo "== Installing systemd units (repo path: $REPO_DIR, user: $SERVICE_USER) =="
for unit in dji-ndi-capture.service dji-gimbal-control.service dji-status.service; do
  sed \
    -e "s#/home/pi/dji-pocket-3-rasp#${REPO_DIR}#g" \
    -e "s#User=pi#User=${SERVICE_USER}#g" \
    "$REPO_DIR/pi/systemd/$unit" > "/etc/systemd/system/$unit"
done

mkdir -p /run/dji-pocket3
chown "$SERVICE_USER":"$SERVICE_USER" /run/dji-pocket3 || true

systemctl daemon-reload
for unit in dji-ndi-capture.service dji-gimbal-control.service dji-status.service; do
  systemctl enable "$unit"
done

cat <<'EOF'

== Done ==
Units installed but NOT started yet — review docs/PHASES.md and confirm
Phases 1-3 work manually before enabling autostart in production:

  sudo systemctl start dji-status.service          # safe any time
  sudo systemctl start dji-ndi-capture.service      # needs NDI SDK set up, see pi/video/README.md
  sudo systemctl start dji-gimbal-control.service   # runs with --mock until Phase 4/5 are done

Check status with:
  systemctl status dji-ndi-capture dji-gimbal-control dji-status
  journalctl -u dji-ndi-capture -f
EOF
