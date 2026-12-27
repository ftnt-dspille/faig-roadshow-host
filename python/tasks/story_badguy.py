#!/usr/bin/env python3
"""Badguy station story material (design §1.5) - data and placeholders only.

Installs, on every seat:
  /usr/local/lib/lab-host/shadow-ai-traffic.py  the shadow-AI traffic
      generator STUB (AI-app traffic the FortiGate sees as appcat=GenAI) -
      deliberately inert until the capstone chapter lands
  /usr/local/share/lab-host/badguy-story.json   the misbehaving-agent seeds
      the capstone will grade against (agent identity pattern, findable
      log pattern) - data, nothing executes

Nothing here is ever activated by this task: no timers, no runs. Activation
rides the capstone chapter's seeding step (STORYBOARD-fortiagent.md), which
isn't written yet - the goodguy seat carries the same files, inert.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _labhost as lab

STUB = lab.repo_root() / "tools" / "shadow-ai-traffic.py"
SEEDS = lab.repo_root() / "tools" / "badguy-story.json"
STUB_DEST = lab.LIB_DIR / "shadow-ai-traffic.py"
SEEDS_DEST = lab.SHARE_DIR / "badguy-story.json"


def main() -> int:
    if not lab.desktop_user():
        print("story_badguy: OK no desktop user on this VM; skipped")
        return 0
    changed = []
    if lab.write_if_different(STUB_DEST, STUB.read_text(), mode=0o755):
        changed.append("shadow-ai-traffic.py (stub)")
    if lab.write_if_different(SEEDS_DEST, SEEDS.read_text()):
        changed.append("badguy-story.json (seeds)")
    station = lab.instance().get("STATION", "")
    armed = f"present but inert ({station or 'unprovisioned'} seat)"
    lab.status_file(
        "story-status.txt",
        f"story: {armed}; activation rides the capstone chapter (not written); "
        f"seeds at {SEEDS_DEST}; stub at {STUB_DEST}\n")
    state = "CHANGED " + ", ".join(changed) if changed else "OK unchanged"
    print(f"story_badguy: {state}; story {armed}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
