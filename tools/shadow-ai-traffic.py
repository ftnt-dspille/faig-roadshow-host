#!/usr/bin/env python3
"""STUB - shadow-AI traffic generator (badguy station story material).

Placeholder for the capstone chapter's seeding step (STORYBOARD-fortiagent.md,
capstone seeding): AI-app traffic that the FortiGate sees as appcat=GenAI on
its path, giving the edge-visibility beat its traffic to show.

It deliberately does NOT generate traffic yet. The real generator and its
activation (systemd timer or instructor-triggered run) land with the capstone
chapter; until then this prints the plan it WOULD execute, derived from this
VM's instance.env. Nothing in the repo arms it automatically.

    shadow-ai-traffic --plan
"""
import argparse
import sys
from pathlib import Path

INSTANCE_FILE = Path("/etc/lab-host/instance.env")


def instance() -> dict:
    values = {}
    try:
        for line in INSTANCE_FILE.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    except OSError:
        pass
    return values


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", action="store_true",
                        help="print the plan (the only mode while this is a stub)")
    parser.parse_args()
    inst = instance()
    station = inst.get("STATION", "(unprovisioned)")
    print("shadow-ai-traffic: STUB - nothing was sent; the real generator "
          "lands with the capstone chapter")
    print(f"  station       : {station}")
    print(f"  student       : {inst.get('STUDENT_ID', '(unset)')}")
    print(f"  gateway       : {inst.get('GATEWAY_URL', '(unset)')}")
    print("  would generate: synthetic GenAI-app flows (appcat=GenAI) over the "
          "pod path, rate-limited, tagged for the capstone hunt")
    print("  activation    : capstone seeding step (STORYBOARD-fortiagent.md) "
          "- not written yet")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
