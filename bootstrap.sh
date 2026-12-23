#!/usr/bin/env bash
# One-time installer for a fresh guest. Assumes this repo was already cloned
# to /opt/lab-host (see README). Run as root: bash /opt/lab-host/bootstrap.sh
set -euo pipefail

REPO=/opt/lab-host
ENV_FILE=/etc/lab-sync.env

[ "$(id -u)" = 0 ] || { echo "run as root"; exit 1; }
[ -d "$REPO/.git" ] || { echo "$REPO is not a git clone"; exit 1; }

export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq git python3 >/dev/null
if [ "${INSTALL_ANSIBLE:-0}" = 1 ]; then
  apt-get install -y -qq ansible >/dev/null || echo "WARN: ansible install failed; python applier stays in charge"
fi

# Mirror URL: default to the mirror this clone came from, overridable.
mirror="$(git -C "$REPO" remote get-url origin 2>/dev/null || echo "")"
cat > "$ENV_FILE" <<EOF
# root-only; sourced by /opt/lab-host/sync/sync.sh
MIRROR_URL=${mirror}
EOF
chmod 600 "$ENV_FILE"

install -m 0755 "$REPO/sync/sync.sh" /usr/local/sbin/lab-sync
install -m 0644 "$REPO/sync/lab-sync.service" /etc/systemd/system/lab-sync.service
install -m 0644 "$REPO/sync/lab-sync.timer" /etc/systemd/system/lab-sync.timer
systemctl daemon-reload
systemctl enable lab-sync.service

# first apply, synchronous, so a failed bootstrap fails loudly
/usr/local/sbin/lab-sync
echo "bootstrap complete: lab-sync enabled; current rev: $(git -C "$REPO" rev-parse --short HEAD)"
