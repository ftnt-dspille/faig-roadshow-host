#!/usr/bin/env python3
"""A new lab's browser starts without the windows of whoever used the desktop before.

Firefox offers to restore a session that wasn't closed properly. This removes that session once, on a lab that is
still nobody's, and then leaves a marker: a session that a student leaves later is never touched. It waits while a
browser is open.
"""
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _labhost as lab

MARKER = Path("/var/lib/lab-host/browser-first-start")
PROFILES = "snap/firefox/common/.mozilla/firefox"
SESSION = ("sessionstore.jsonlz4", "sessionstore-backups", "sessionCheckpoints.json")


def browser_open() -> bool:
    return subprocess.run(["pgrep", "-f", "firefox"], capture_output=True).returncode == 0


def main() -> int:
    user = lab.desktop_user()
    if not user or lab.instance_field("STUDENT_ID") != lab.UNASSIGNED or MARKER.exists():
        print("browser_first_start: OK nothing to do")
        return 0
    if browser_open():
        print("browser_first_start: OK a browser is open; left alone")
        return 0
    gone = 0
    for profile in (Path(user[1]) / PROFILES).glob("*.default*"):
        for path in (profile / name for name in SESSION):
            if path.is_dir():
                shutil.rmtree(path)
            elif path.exists():
                path.unlink()
            else:
                continue
            gone += 1
    MARKER.parent.mkdir(parents=True, exist_ok=True)
    MARKER.write_text("done\n")
    print(f"browser_first_start: CHANGED removed {gone} session file(s) of the image")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
