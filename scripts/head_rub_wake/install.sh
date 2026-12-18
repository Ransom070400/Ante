#!/bin/sh
# Install the head-rub watcher on a Reachy Mini Wireless and choose Ante as its startup app.
# Usage: install.sh [robot-address]
set -eu
robot="pollen@${1:-reachy-mini.local}"
cd "$(dirname "$0")"
ssh "$robot" mkdir -p head-rub-wake
scp head_rub_wake.py head-rub-wake.service "$robot:head-rub-wake/"
ssh "$robot" 'set -e
sudo cp head-rub-wake/head-rub-wake.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable head-rub-wake
sudo systemctl restart head-rub-wake
curl -fsS -X PUT -H "Content-Type: application/json" -d "{\"startup_app\":\"ante\"}" http://localhost:8000/api/apps/startup-app'
echo
echo "Done. Put Reachy to sleep, then rub its head or push an antenna to wake it."
