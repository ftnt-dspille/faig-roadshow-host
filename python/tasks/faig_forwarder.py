#!/usr/bin/env python3
"""faig-forwarder systemd service (design §1.4, constraint F-C).

Installs and wires the localhost plain-HTTP forwarder that lets the FortiAgent
engine talk to the gateway despite the engine's TLS quirks, configured from
instance.env's GATEWAY_URL:

  127.0.0.1:19090  ->  $GATEWAY_URL   (loopback only, certificate checked)

The provider URL the engine gets (fortiagent_station task) is then
http://127.0.0.1:19090/ai/openai/v1; the motd and bookmarks keep pointing the
student at the gateway's real URL for everything else.

Design-doc note: §1.4 says "systemd user service"; this ships as a system
service (DynamicUser) because
lab-sync applies at boot without a user session and a user unit would need
lingering. Same behavior, no linger dependency - flagged in ROLLOUT.md.
"""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _labhost as lab

SCRIPT = lab.repo_root() / "forwarder" / "faig-forwarder.py"
UNIT = lab.repo_root() / "forwarder" / "faig-forwarder.service"
DEST_SCRIPT = lab.LIB_DIR / "faig-forwarder.py"
DEST_UNIT = Path("/etc/systemd/system/faig-forwarder.service")
ENV_FILE = Path("/etc/lab-host/forwarder.env")
SERVICE = "faig-forwarder"


def systemctl(*args: str) -> str:
    out = subprocess.run(["systemctl", *args], capture_output=True, text=True)
    return (out.stdout + out.stderr).strip()


def main() -> int:
    gateway = lab.instance_field("GATEWAY_URL")
    if not gateway and lab.instance_field("STUDENT_ID") == lab.UNASSIGNED and ENV_FILE.is_file():
        systemctl("disable", "--now", SERVICE)  # it still points at the gateway the image was saved with
        ENV_FILE.unlink()
        print("faig_forwarder: CHANGED stopped; this lab has no gateway")
        return 0
    if not gateway:
        print("faig_forwarder: OK no GATEWAY_URL on this VM; service left alone")
        return 0
    changed = []
    if lab.write_if_different(DEST_SCRIPT, SCRIPT.read_text(), mode=0o755):
        changed.append("script")
    if lab.write_if_different(DEST_UNIT, UNIT.read_text()):
        changed.append("unit")
    env = (f"# generated from instance.env by the faig-roadshow-host repo\n"
           f"UPSTREAM_URL={gateway}\nLISTEN_PORT={lab.FORWARDER_PORT}\n"
           f"TLS_VERIFY={lab.instance_field('GATEWAY_TLS_VERIFY') or 'yes'}\n")
    if lab.write_if_different(ENV_FILE, env):
        changed.append("config")
    if changed:
        systemctl("daemon-reload")
    systemctl("enable", SERVICE)  # idempotent, quiet
    active = systemctl("is-active", SERVICE) == "active"
    if changed or not active:
        systemctl("restart", SERVICE)
        active = systemctl("is-active", SERVICE) == "active"
    state = "CHANGED " + ", ".join(changed) if changed else "OK unchanged"
    target = f"127.0.0.1:{lab.FORWARDER_PORT} -> {gateway}"
    print(f"faig_forwarder: {state}; {target}; service "
          f"{'active' if active else 'NOT ACTIVE (check journalctl -u faig-forwarder)'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
