#!/usr/bin/env python3
"""Lab notes on the web desktop: the guide's commands for this station, with Copy buttons.

The page is built from the guide and comes with it, so nothing of it is in this repo: GUIDE_URL in instance.env is
the guide's address, and this fetches desktop-notes/ws-<station>.html from there. When the guide doesn't answer, the
page from last time stays. The icon appears once there is a page to open.
"""
import re
import ssl
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _labhost as lab

DESKTOP_ENTRY = """[Desktop Entry]
Version=1.0
Type=Application
Name=Lab Notes
Comment=The commands you run on this desktop, ready to copy
Exec=firefox {page}
Icon=accessories-text-editor
Terminal=false
Categories=Documentation;
"""


def notes_url(guide: str, station: str) -> str:
    """The page's address, or "" when this machine has no guide or no known station."""
    if not re.match(r"https?://", guide) or station not in lab.STATION_THEMES:
        return ""
    return f"{guide.rstrip('/')}/desktop-notes/ws-{station}.html"


def fetch(url: str) -> str:
    """The page, or "" when it isn't there. The lab's guide has a self-signed certificate."""
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    try:
        with urllib.request.urlopen(url, timeout=10, context=context) as reply:
            text = reply.read().decode()
    except (OSError, ValueError):
        return ""
    return text if "<title>Lab notes" in text else ""


def main() -> int:
    user = lab.desktop_user()
    if not user:
        print("desktop_notes: OK no desktop user on this VM; skipped")
        return 0
    name, home = user
    page = Path(home) / "lab-notes.html"
    url = notes_url(lab.instance_field("GUIDE_URL"), lab.instance_field("STATION"))
    text = fetch(url) if url else ""
    changed = []
    if text and lab.write_if_different(page, text, owner=name):
        changed.append("notes")
    icon = Path(home) / "Desktop" / "lab-notes.desktop"
    if page.is_file() and icon.parent.is_dir() and lab.write_if_different(
            icon, DESKTOP_ENTRY.format(page=page), 0o755, name):
        changed.append("icon")
    if changed:
        print(f"desktop_notes: CHANGED {', '.join(changed)}")
    else:
        print(f"desktop_notes: OK {'unchanged' if text else 'no notes page from the guide; kept what is here'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
