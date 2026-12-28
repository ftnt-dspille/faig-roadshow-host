#!/usr/bin/env python3
"""The lab's status page and its regular health check, on the lab controller only.

The controller is the machine with /fabric/app/inventory.yml. The page is python/lab_status.py. The check runs after
every update and every ten minutes, so the page always has a recent result.
"""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _labhost as lab

RUN = "/usr/bin/python3 /opt/lab-host/python/lab_status.py"
UNITS = {
    "lab-status.service": f"""[Unit]
Description=The lab's status page
After=network-online.target

[Service]
ExecStart={RUN} serve
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
""",
    "lab-status-check.service": f"""[Unit]
Description=Check the lab's devices for the status page
After=fsh-onboard.service

[Service]
Type=oneshot
ExecStart={RUN} check
""",
    "lab-status-check.timer": """[Unit]
Description=Check the lab's devices every ten minutes

[Timer]
OnActiveSec=1min
OnUnitActiveSec=10min

[Install]
WantedBy=timers.target
""",
    "lab-update-all.service": f"""[Unit]
Description=Get lab updates on this machine and the desktops, then check the lab

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/lab-sync
ExecStart=-/usr/bin/python3 /opt/lab-host/python/lab_play.py /opt/lab-host/ansible/update-desktops.yml
ExecStart={RUN} check
""",
}


def main() -> int:
    if not Path("/fabric/app/inventory.yml").is_file():
        print("status_page: OK not the lab controller; skipped")
        return 0
    changed = [name for name, text in UNITS.items()
               if lab.write_if_different(Path("/etc/systemd/system") / name, text)]
    if changed:
        subprocess.run(["systemctl", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "enable", "--now", "lab-status.service", "lab-status-check.timer"], check=True, capture_output=True)
    # Pick up a new version of the page itself. It takes a second, and nothing depends on it.
    subprocess.run(["systemctl", "restart", "lab-status.service"], check=True)
    print(f"status_page: {'CHANGED ' + ', '.join(changed) if changed else 'OK unchanged'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
