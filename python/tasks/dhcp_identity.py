#!/usr/bin/env python3
"""Give each desktop its own address on the AI Users network.

Both desktops come from one image, so they share a machine-id. networkd builds
its DHCP client id from that, the FortiGate takes the two for one computer, and
both get the same address. Identify by network card instead.

Only the AI Users port changes; the management port is left alone. Skips when
the image's netplan file has no ai-users entry.
"""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _labhost as lab

NETPLAN = Path("/etc/netplan")
DEST = NETPLAN / "60-lab-host-dhcp-identity.yaml"
PORT = "ens4"
# netplan merges this into the ai-users entry of the image's own file
CONTENT = """# managed by the faig-roadshow-host repo (python/tasks/dhcp_identity.py)
network:
  version: 2
  ethernets:
    ai-users:
      dhcp-identifier: mac
"""


def has_ai_users(folder: Path) -> bool:
    return any("ai-users:" in f.read_text() for f in folder.glob("*.yaml") if f.name != DEST.name)


def main() -> int:
    if not has_ai_users(NETPLAN):
        print("dhcp_identity: OK no ai-users port in netplan on this VM; skipped")
        return 0
    if not lab.write_if_different(DEST, CONTENT, mode=0o600):
        print("dhcp_identity: OK unchanged")
        return 0
    try:
        for cmd in (["netplan", "generate"], ["networkctl", "reload"],
                    ["networkctl", "reconfigure", PORT]):
            subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        DEST.unlink(missing_ok=True)  # so the next sync tries again
        print(f"dhcp_identity: FAILED ({getattr(exc, 'stderr', '') or exc}); file removed")
        return 1
    print(f"dhcp_identity: CHANGED {PORT} now asks for an address by its network card")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
