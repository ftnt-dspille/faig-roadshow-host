#!/usr/bin/env python3
"""Prove the sync loop - and name the seat (design §1.2).

The motd is the grading artifact: any screenshot of a terminal proves which
station took it. The identity block renders from /etc/lab-host/instance.env;
without it the motd says "station not provisioned" loudly (a visibly broken
desktop beats a silently wrong one). Idempotent; needs no network.
"""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _labhost as lab

REV = lab.rev()
MOTD = Path("/etc/motd")
POLICIES = Path("/etc/firefox/policies/policies.json")


def managed_lines() -> list[str]:
    return [
        f"\n  This host is managed by the faig-roadshow-host repo (rev {REV}).",
        "  Config changes flow through the repo - reboot or run: systemctl start lab-sync",
    ]


def bookmarks_note() -> str:
    try:
        bookmarks = len(json.loads(POLICIES.read_text())
                        ["policies"]["Bookmarks"])
        return f"bookmarks : {bookmarks} rendered from rev {REV} (Firefox policies)"
    except (OSError, ValueError, KeyError, TypeError):
        return "bookmarks : not rendered (instance data missing?)"


def forwarder_note() -> str:
    env = lab.read_env_file("/etc/lab-host/forwarder.env")
    upstream = env.get("UPSTREAM_URL", "")
    if not upstream:
        return "forwarder : not configured (no GATEWAY_URL on this VM)"
    probe = subprocess.run(
        ["systemctl", "is-active", "faig-forwarder"],
        capture_output=True, text=True,
    ).stdout.strip()
    return (f"forwarder : 127.0.0.1:{env.get('LISTEN_PORT', '19090')} -> "
            f"{upstream} ({probe or 'unknown'})")


def agent_note() -> str:
    """Only claim the agent is set up when the station task recorded it."""
    if (lab.STATUS_DIR / "fortiagent-status.txt").is_file():
        return (f"agent     : FortiAgent provider '{lab.PROVIDER_ID}' set up "
                "via the localhost forwarder")
    return "agent     : FortiAgent not set up on this VM"


def identity_lines(inst: dict) -> list[str]:
    if not lab.desktop_user() and not inst.get("STATION"):
        return []  # a service VM, not a student seat
    if not (inst.get("STATION") or inst.get("GATEWAY_URL")):
        return [
            "  station   : NOT PROVISIONED",
            "              write /etc/lab-host/instance.env (see the repo README) -",
            "              the desktop stays visibly broken until then, by design",
        ]
    station, student = inst.get("STATION", ""), lab.student(inst)
    theme = lab.station_theme(station)
    key = lab.key_name(inst)
    secret_state = "present" if lab.secret_field("STATION_KEY_SECRET") else "absent"
    gateway = inst.get("GATEWAY_URL") or "(set when the lab gets its student)"
    lines = [f"  station   : {station} · {student or '(no student id)'}",
             f"  scenario  : {theme['scenario']}"]
    if station and inst.get("STUDENT_ID") and not student:  # nobody's lab yet: the same text on every copy
        return [f"  station   : {station}", lines[1], "  gateway   : your instructor gives you its address"]
    if station == "badguy":
        lines.append("              story seeds + shadow-AI stub installed "
                     "(inert; capstone arms them)")
    lines += [
        f"  gateway   : {gateway}",
        f"  key       : {key or '(unnamed)'} ({secret_state} on this VM)",
        f"  {agent_note()}",
        f"  terminal  : lab-terminal launcher + Ctrl+Alt+T (window title names "
        "this seat)",
        f"  {bookmarks_note()}",
        f"  {forwarder_note()}",
        f"  sync      : rev {REV}; changes flow through the repo",
    ]
    return lines


def main() -> int:
    body = managed_lines() + [""] + identity_lines(lab.instance()) + ["\n"]
    MOTD.write_text("\n".join(body))
    print(f"motd task: wrote identity motd for rev {REV}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
