#!/usr/bin/env python3
"""Let snap apps such as Firefox open on the KasmVNC desktop.

The desktop's startup file (~/.vnc/xstartup) starts XFCE without XAUTHORITY.
Firefox is a snap, and a snap doesn't look for ~/.Xauthority on its own, so it
can't open the display. This adds the export to the startup file, before XFCE
starts. It takes effect the next time the desktop session starts.

Skips cleanly when there is no desktop user or no KasmVNC startup file.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _labhost as lab

EXPORT = 'export XAUTHORITY="$HOME/.Xauthority"'


def with_export(text: str) -> str:
    """The startup file with the export right after its #! line."""
    lines = text.splitlines()
    if EXPORT in lines:
        return text
    lines.insert(1 if lines and lines[0].startswith("#!") else 0, EXPORT)
    return "\n".join(lines) + "\n"


def main() -> int:
    user = lab.desktop_user()
    startup = Path(user[1]) / ".vnc" / "xstartup" if user else None
    if not startup or not startup.is_file():
        print("desktop_session: OK no KasmVNC desktop on this VM; skipped")
        return 0
    changed = lab.write_if_different(startup, with_export(startup.read_text()), 0o775, user[0])
    print(f"desktop_session: {'CHANGED xstartup' if changed else 'OK unchanged'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
