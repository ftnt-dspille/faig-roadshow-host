#!/usr/bin/env bash
# lab-sync: clone-or-pull /opt/lab-host, then apply. Safe to run at every boot:
# offline remote or failed apply never blocks the boot (logs and exits 0).
set -uo pipefail

REPO=/opt/lab-host
ENV_FILE=/etc/lab-sync.env
SECRETS=/etc/lab-host/secrets.env
LOG=/var/log/lab-sync.log
BRANCH=main

log() { echo "$(date -Is) lab-sync: $*" | tee -a "$LOG"; }

# ENV_FILE path is a variable by design
# shellcheck disable=SC1090
[ -f "$ENV_FILE" ] && . "$ENV_FILE"
MIRROR_URL="${MIRROR_URL:-}"

if [ ! -d "$REPO/.git" ]; then
  if [ -z "$MIRROR_URL" ]; then
    log "no $ENV_FILE and no clone; set MIRROR_URL and rerun"
    exit 0
  fi
  git clone --depth 1 -b "$BRANCH" "$MIRROR_URL" "$REPO" >>"$LOG" 2>&1 \
    || { log "clone from $MIRROR_URL failed (offline?)"; exit 0; }
  log "cloned $MIRROR_URL"
else
  git -C "$REPO" fetch origin "$BRANCH" >>"$LOG" 2>&1 \
    || { log "fetch failed (offline?); keeping last-applied state"; exit 0; }
  git -C "$REPO" reset --hard "origin/$BRANCH" >>"$LOG" 2>&1
fi

rev="$(git -C "$REPO" rev-parse --short HEAD 2>/dev/null || echo '?')"
log "at rev $rev; applying"

# keep the running sync script in step with the repo
if ! cmp -s "$REPO/sync/sync.sh" /usr/local/sbin/lab-sync 2>/dev/null; then
  install -m 0755 "$REPO/sync/sync.sh" /usr/local/sbin/lab-sync
  log "refreshed /usr/local/sbin/lab-sync from repo"
fi
if ! cmp -s "$REPO/sync/lab-sync.service" /etc/systemd/system/lab-sync.service 2>/dev/null; then
  install -m 0644 "$REPO/sync/lab-sync.service" /etc/systemd/system/lab-sync.service
  systemctl daemon-reload
  log "refreshed lab-sync.service from repo"
fi

# Secrets contract: /etc/lab-host/secrets.env (root-only, KEY=VALUE lines,
# parsed literally - values may contain any printable character). Exported to
# the apply environment only; never logged.
# Instance contract: /etc/lab-host/instance.env (root 0644, NO secrets - the
# non-secret twin; STATION, STUDENT_ID, GATEWAY_URL, FGT/FMG/FAZ_URL,
# HANDOUT_URL). Same loader; missing file just means "not provisioned" and
# the tasks skip cleanly.
load_env_file() {
  [ -f "$1" ] || return 0
  exports="$(python3 - "$1" <<'PY'
import shlex, sys
for line in open(sys.argv[1]):
    line = line.strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    k, v = line.split("=", 1)
    k = k.strip().removeprefix("export ").strip()
    print("export %s=%s" % (k, shlex.quote(v.strip())))
PY
)"
  eval "$exports"
}
load_env_file "$SECRETS"
INSTANCE=/etc/lab-host/instance.env
load_env_file "$INSTANCE"

if command -v ansible-playbook >/dev/null 2>&1; then
  # log failing is not a real branch here
  # shellcheck disable=SC2015
  ansible-playbook -i "$REPO/ansible/inventory.ini" "$REPO/ansible/site.yml" >>"$LOG" 2>&1 \
    && log "applied via ansible ($rev)" \
    || { log "ansible apply FAILED at $rev"; exit 0; }
else
  # shellcheck disable=SC2015
  python3 "$REPO/python/apply.py" >>"$LOG" 2>&1 \
    && log "applied via python ($rev)" \
    || { log "python apply FAILED at $rev"; exit 0; }
fi
