#!/usr/bin/env python3
"""Per-station wallpaper and badge (design §1.5): the badguy seat differs by
data - station colors and words rendered from the repo template - never by a
second image. Converting a pod's seat is one line of instance.env.

- Renders templates/wallpaper.svg into /usr/local/share/lab-host/wallpaper.svg
  with the station theme (goodguy teal/green, badguy red/amber, neutral for
  an unprovisioned seat - a visibly broken desktop beats a silently wrong one).
- Points every monitor/workspace backdrop in the desktop user's xfconf
  xfce4-desktop channel at the rendered file (idempotent set-if-different).

Skips cleanly when there is no desktop user / xfconf state. Note: the edit is
a file edit, so it lands on the next session start; lab-sync applies at boot,
before login, which is the normal path.
"""
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _labhost as lab

WALLPAPER = lab.SHARE_DIR / "wallpaper.svg"
TEMPLATE = lab.repo_root() / "templates" / "wallpaper.svg"


def wallpaper_text(inst: dict) -> str:
    station = inst.get("STATION", "")
    theme = lab.station_theme(station)
    student = lab.student(inst)
    if station:
        headline = f"{station.upper()} STATION"
        key = lab.key_name(inst)
        subline = f"{student} · key {key}" if student and key \
            else (student or ("" if inst.get("STUDENT_ID") else "seat identity pending"))
    else:
        headline = "STATION NOT PROVISIONED"
        subline = "write /etc/lab-host/instance.env (see the repo README)"
    subs = {
        "BG_TOP": theme["bg_top"],
        "BG_BOTTOM": theme["bg_bottom"],
        "ACCENT": theme["accent"],
        "FG": theme["fg"],
        "MUTED": theme["muted"],
        "STATION_UPPER": headline,
        "SUBLINE": subline,
        "SCENARIO": theme["scenario"],
    }
    return lab.render_template(TEMPLATE, subs)


def set_backdrops(channel_file: Path, wallpaper: str) -> bool:
    """Point every existing monitor/workspace last-image at the wallpaper."""
    tree = ET.parse(channel_file)
    root = tree.getroot()
    changed = False
    for prop in root.findall("./property[@name='backdrop']//"
                             "property[@name='last-image']"):
        if prop.get("value") != wallpaper:
            prop.set("value", wallpaper)
            changed = True
    if not changed:
        return False
    ET.indent(tree)
    tree.write(channel_file, encoding="utf-8", xml_declaration=True)
    return True


def ensure_svg_support() -> str:
    """XFCE draws an SVG backdrop only with the librsvg image loader."""
    if any(Path("/usr/lib").glob("*/gdk-pixbuf-2.0/*/loaders/*svg*")):
        return ""
    env = dict(os.environ, DEBIAN_FRONTEND="noninteractive")
    try:
        for cmd in (["apt-get", "update", "-qq"],
                    ["apt-get", "install", "-y", "-qq", "librsvg2-common"]):
            subprocess.run(cmd, env=env, check=True, capture_output=True, timeout=180)
        return "svg support"
    except (OSError, subprocess.SubprocessError) as exc:  # offline: next sync retries
        print(f"desktop_look: OK SVG support not installed ({type(exc).__name__}); "
              "the wallpaper stays blank until a later sync installs it")
        return ""


def main() -> int:
    user = lab.desktop_user()
    if not user:
        print("desktop_look: OK no desktop user on this VM; skipped")
        return 0
    name, home = user
    changed = []
    if ensure_svg_support():
        changed.append("svg support")
    if lab.write_if_different(WALLPAPER, wallpaper_text(lab.instance())):
        changed.append("wallpaper.svg")
    channel = lab.xfconf_dir(home) / "xfce4-desktop.xml"
    if channel.is_file():
        if set_backdrops(channel, str(WALLPAPER)):
            changed.append("backdrop")
        lab.chown(channel, name)
    else:
        print(f"desktop_look: OK no xfconf channel at {channel}; backdrop skipped")
    state = "CHANGED " + ", ".join(changed) if changed else "OK unchanged"
    print(f"desktop_look: {state}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
