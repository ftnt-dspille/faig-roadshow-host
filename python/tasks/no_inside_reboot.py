#!/usr/bin/env python3
"""Refuse a reboot from inside the lab controller, which is a container in Fabric Studio.

Such a reboot gives the container new network ports that Fabric Studio doesn't connect, so the machine runs but
can't be reached until someone powers it off and on there. This masks reboot.target, so `reboot` says no. Powering
off still works. The desktops are virtual machines and restart normally, so they're left alone.
"""
import subprocess
from pathlib import Path

MASK = Path("/etc/systemd/system/reboot.target")


def main() -> int:
    if not Path("/fabric/app/inventory.yml").is_file():
        print("no_inside_reboot: OK not the lab controller; skipped")
        return 0
    if MASK.is_symlink() and str(MASK.readlink()) == "/dev/null":
        print("no_inside_reboot: OK unchanged")
        return 0
    subprocess.run(["systemctl", "mask", "reboot.target"], check=True, capture_output=True)
    print("no_inside_reboot: CHANGED reboot.target masked")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
