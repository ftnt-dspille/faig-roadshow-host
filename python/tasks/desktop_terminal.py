#!/usr/bin/env python3
"""Terminal UX: easy to open, impossible to misread (design §1.2).

- /etc/lab-host/station-env.sh - generated from instance.env; exports the
  seat's identity (LAB_STATION, LAB_STUDENT, FAIG_URL, LAB_KEY_NAME) and sets
  the interactive window title ("goodguy · student03") via PROMPT_COMMAND.
- XFCE keybind Ctrl+Alt+T -> xfce4-terminal, planted in the desktop user's
  xfconf channel file (idempotent set-if-different).
- /usr/local/bin/lab-terminal + a .desktop launcher on the Desktop and in
  /usr/local/share/applications (Whisker favorites deliberately skipped -
  panel XML is fiddly; keybind + desktop icon carry the UX, design §1.2).
- A Web Browser icon on the Desktop, next to Lab Notes.
- ~/.config/xfce4/helpers.rc names the terminal, files and browser apps. Without
  it the dock's icons ask the student to choose an application.
- xfce4-terminal pastes several lines without a warning window.
- ~/.bashrc sources station-env.sh (marker-guarded) so every terminal,
  keybind- or launcher-opened, starts with the identity loaded.

Everything is idempotent and skips cleanly when the desktop user or the
xfconf state is missing (a fresh non-desktop guest must stay untouched).
"""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _labhost as lab

KEYBIND = "<Primary><Alt>T"
KEY_COMMAND = "xfce4-terminal"
BIN_LAB_TERMINAL = Path("/usr/local/bin/lab-terminal")
APPLICATIONS = Path("/usr/local/share/applications/lab-terminal.desktop")
BASHRC_MARKER = "# lab-host station identity (managed by faig-roadshow-host)"

LAB_TERMINAL_SH = """#!/bin/sh
# Lab station terminal: identity preloaded from station-env.sh, then a plain
# xfce4-terminal. Installed by the faig-roadshow-host repo.
[ -r /etc/lab-host/station-env.sh ] && . /etc/lab-host/station-env.sh
exec xfce4-terminal "$@"
"""

DESKTOP_ENTRY = """[Desktop Entry]
Version=1.0
Type=Application
Name=Lab Terminal
Comment=Terminal for this lab station (identity preloaded)
Exec=lab-terminal
Icon=utilities-terminal
Terminal=false
Categories=System;TerminalEmulator;
"""


BROWSER_ENTRY = """[Desktop Entry]
Version=1.0
Type=Application
Name=Web Browser
Comment=Firefox
Exec=firefox
Icon=org.xfce.webbrowser
Terminal=false
Categories=Network;WebBrowser;
"""

HELPERS = "TerminalEmulator=xfce4-terminal\nFileManager=thunar\nWebBrowser=firefox\n"
TERMINAL_SETTINGS = """<?xml version="1.1" encoding="UTF-8"?>

<channel name="xfce4-terminal" version="1.0">
  <property name="misc-show-unsafe-paste-dialog" type="bool" value="false"/>
</channel>
"""


def station_env_text(inst: dict) -> str:
    station, student = inst.get("STATION", ""), inst.get("STUDENT_ID", "")
    title = " · ".join(part for part in (station, student) if part)
    subs = {
        "REV": lab.rev(),
        "STATION": lab.sh(station),
        "STUDENT_ID": lab.sh(student),
        "GATEWAY_URL": lab.sh(inst.get("GATEWAY_URL", "")),
        "KEY_NAME": lab.sh(lab.key_name(inst)),
        "LAB_TITLE": lab.sh(title),
    }
    return lab.render_template(lab.repo_root() / "templates" / "station-env.sh", subs)


def set_keybind(channel_file: Path) -> bool:
    """Plant KEYBIND -> KEY_COMMAND in the xfconf XML (idempotent)."""
    tree = ET.parse(channel_file)
    root = tree.getroot()
    commands = root.find("./property[@name='commands']")
    if commands is None:
        commands = ET.SubElement(root, "property",
                                 {"name": "commands", "type": "empty"})
    custom = commands.find("./property[@name='custom']")
    if custom is None:
        custom = ET.SubElement(commands, "property",
                               {"name": "custom", "type": "empty"})
    existing = custom.find(f"./property[@name='{KEYBIND}']")
    if existing is not None:
        wanted = {"name": KEYBIND, "type": "string", "value": KEY_COMMAND}
        if existing.attrib == wanted and existing.find(
                "./property[@name='startup-notify'][@value='true']") is not None:
            return False
        custom.remove(existing)
    prop = ET.SubElement(custom, "property",
                         {"name": KEYBIND, "type": "string",
                          "value": KEY_COMMAND})
    ET.SubElement(prop, "property", {"name": "startup-notify",
                                     "type": "bool", "value": "true"})
    ET.indent(tree)
    tree.write(channel_file, encoding="utf-8", xml_declaration=True)
    return True


def ensure_bashrc(home: str) -> bool:
    bashrc = Path(home) / ".bashrc"
    if not bashrc.is_file():
        return False
    text = bashrc.read_text()
    if BASHRC_MARKER in text:
        return False
    block = (f"\n{BASHRC_MARKER}\n"
             "[ -r /etc/lab-host/station-env.sh ] && . /etc/lab-host/station-env.sh\n")
    bashrc.write_text(text + block)
    return True


def main() -> int:
    changed = []
    user = lab.desktop_user()
    if not user:
        print("desktop_terminal: OK no desktop user on this VM; skipped")
        return 0
    name, home = user
    env_changed = lab.write_if_different(
        "/etc/lab-host/station-env.sh",
        station_env_text(lab.instance()),
        owner=name,
    )
    if env_changed:
        changed.append("station-env.sh")
    if lab.write_if_different(BIN_LAB_TERMINAL, LAB_TERMINAL_SH, mode=0o755):
        changed.append("lab-terminal")
    if lab.write_if_different(APPLICATIONS, DESKTOP_ENTRY):
        changed.append("launcher(applications)")
    desktop = Path(home) / "Desktop"
    if desktop.is_dir() and lab.write_if_different(
            desktop / "lab-terminal.desktop", DESKTOP_ENTRY, mode=0o755, owner=name):
        changed.append("launcher(Desktop)")
    if desktop.is_dir() and lab.write_if_different(
            desktop / "web-browser.desktop", BROWSER_ENTRY, mode=0o755, owner=name):
        changed.append("browser icon")
    helpers = Path(home) / ".config" / "xfce4" / "helpers.rc"
    if helpers.parent.is_dir() and lab.write_if_different(helpers, HELPERS, owner=name):
        changed.append("helpers.rc")
    # A settings file that is already there belongs to XFCE, which rewrites it.
    terminal = lab.xfconf_dir(home) / "xfce4-terminal.xml"
    if terminal.parent.is_dir() and not terminal.exists():
        lab.write_if_different(terminal, TERMINAL_SETTINGS, owner=name)
        changed.append("terminal settings")
    channel = lab.xfconf_dir(home) / "xfce4-keyboard-shortcuts.xml"
    if channel.is_file():
        if set_keybind(channel):
            changed.append(f"keybind({KEYBIND})")
        lab.chown(channel, name)
    else:
        print(f"desktop_terminal: OK no xfconf channel at {channel}; keybind skipped")
    if ensure_bashrc(home):
        changed.append(".bashrc")
    state = "CHANGED " + ", ".join(changed) if changed else "OK unchanged"
    print(f"desktop_terminal: {state}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
