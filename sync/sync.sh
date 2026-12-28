#!/usr/bin/env bash
# lab-sync: bring /opt/lab-host to the released version, then apply it. Runs at every boot and on a timer, so a
# running lab picks up a change without a restart. An unreachable repo or a failed task never blocks the boot and
# never undoes what is there: it's recorded in /var/lib/lab-host/sync.json, and the next run tries again.
#
#   lab-sync             pull and apply
#   lab-sync --if-new    the timer's run: apply only when the version changed or the last run failed
set -uo pipefail

REPO=/opt/lab-host
ENV_FILE=/etc/lab-sync.env
SECRETS=/etc/lab-host/secrets.env
LOG=/var/log/lab-sync.log
STATE=/var/lib/lab-host/sync.json
# Labs follow the released branch. main is where work is prepared. Override with BRANCH= in $ENV_FILE.
BRANCH=class

log() { echo "$(date -Is) lab-sync: $*" | tee -a "$LOG"; }

# record OK WHY: which version this machine has, and how the last run went. Without a new apply, the time stays.
record() {
  mkdir -p "$(dirname "$STATE")"
  python3 - "$STATE" "$BRANCH" "$(git -C "$REPO" rev-parse --short HEAD 2>/dev/null)" "$1" "$2" <<'PY'
import json, os, sys, time
path, branch, commit, ok, why = sys.argv[1:]
try:
    old = json.load(open(path))
except (OSError, ValueError):
    old = {}
now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
new = {"branch": branch, "commit": commit, "checked_at": now, "reached_git": why != "git", "why": ""}
if why in ("git", "same"):
    new.update(ok=old.get("ok"), applied_at=old.get("applied_at"), why=old.get("why", ""))
else:
    new.update(ok=ok == "yes", applied_at=now, why=why)
with open(path + ".new", "w") as f:
    json.dump(new, f)
os.replace(path + ".new", path)
PY
}

exec 9>/run/lab-sync.lock
flock -w 600 9 || { log "another run is still busy"; exit 0; }

# ENV_FILE path is a variable by design
# shellcheck disable=SC1090
[ -f "$ENV_FILE" ] && . "$ENV_FILE"
MIRROR_URL="${MIRROR_URL:-}"

before="$(git -C "$REPO" rev-parse HEAD 2>/dev/null)"
if [ ! -d "$REPO/.git" ]; then
  if [ -z "$MIRROR_URL" ]; then
    log "no $ENV_FILE and no clone; set MIRROR_URL and rerun"
    exit 0
  fi
  timeout 120 git clone --depth 1 -b "$BRANCH" "$MIRROR_URL" "$REPO" >>"$LOG" 2>&1 \
    || { log "clone from $MIRROR_URL failed (offline?)"; record no git; exit 0; }
  log "cloned $MIRROR_URL"
elif timeout 120 git -C "$REPO" fetch --depth 1 "${MIRROR_URL:-origin}" "$BRANCH" >>"$LOG" 2>&1; then
  git -C "$REPO" reset --hard FETCH_HEAD >>"$LOG" 2>&1
else
  log "fetch of $BRANCH failed (offline?); keeping last-applied state"
  record no git
  [ "${1:-}" = "--if-new" ] && exit 0
fi

if [ "${1:-}" = "--if-new" ] && [ "$before" = "$(git -C "$REPO" rev-parse HEAD)" ] \
  && grep -q '"ok": true' "$STATE" 2>/dev/null; then
  record yes same
  exit 0
fi

rev="$(git -C "$REPO" rev-parse --short HEAD 2>/dev/null || echo '?')"
log "at rev $rev ($BRANCH); applying"

# keep the running sync script and its units in step with the repo
if ! cmp -s "$REPO/sync/sync.sh" /usr/local/sbin/lab-sync 2>/dev/null; then
  install -m 0755 "$REPO/sync/sync.sh" /usr/local/sbin/lab-sync.new
  mv /usr/local/sbin/lab-sync.new /usr/local/sbin/lab-sync # a new file: bash is still reading the old one
  log "refreshed /usr/local/sbin/lab-sync from repo"
fi
for unit in lab-sync.service lab-sync-timer.service lab-sync.timer; do
  if ! cmp -s "$REPO/sync/$unit" "/etc/systemd/system/$unit" 2>/dev/null; then
    install -m 0644 "$REPO/sync/$unit" "/etc/systemd/system/$unit"
    systemctl daemon-reload
    log "refreshed $unit from repo"
  fi
done
systemctl enable --now lab-sync.timer >>"$LOG" 2>&1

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
load_env_file /etc/lab-host/instance.env

failed=""
if command -v ansible-playbook >/dev/null 2>&1; then
  how=ansible
  ansible-playbook -i "$REPO/ansible/inventory.ini" "$REPO/ansible/site.yml" >>"$LOG" 2>&1 \
    || failed="this machine's own setup"
else
  how=python
  python3 "$REPO/python/apply.py" >>"$LOG" 2>&1 || failed="this machine's own setup"
fi
# On the lab controller: the tasks that change the lab's own devices.
if [ -f /fabric/app/inventory.yml ]; then
  python3 "$REPO/python/lab_play.py" "$REPO/ansible/lab.yml" >>"$LOG" 2>&1 \
    || failed="${failed:+$failed and }the lab's devices"
fi
if [ -z "$failed" ]; then
  log "applied via $how ($rev)"
  record yes ""
else
  log "apply FAILED at $rev: $failed"
  record no "failed on $failed; see $LOG"
fi
