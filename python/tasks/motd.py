#!/usr/bin/env python3
"""Prove the sync loop: the motd always names the repo rev that applied it.

Idempotent; needs no network. Any real host task goes in this directory the
same way (or in the ansible role when ansible is installed on the guest).
"""
import subprocess
from pathlib import Path

REV = subprocess.run(
    ["git", "rev-parse", "--short", "HEAD"],
    cwd=Path(__file__).resolve().parents[2],
    capture_output=True, text=True,
).stdout.strip() or "unknown"

MOTD = Path("/etc/motd")
MOTD.write_text(
    f"\n  This host is managed by the faig-roadshow-host repo (rev {REV}).\n"
    f"  Config changes flow through the repo - reboot or run: systemctl start lab-sync\n\n"
)
print(f"motd task: wrote rev {REV}")
