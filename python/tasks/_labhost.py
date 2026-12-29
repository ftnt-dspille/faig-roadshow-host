"""Shared helpers for the lab-host tasks (not a task itself: apply.py skips
files starting with '_').

Two per-VM files feed every task, and neither lives in the repo:

  /etc/lab-host/instance.env  root 0644, NO secrets - the non-secret twin of
      secrets.env, written once per VM by pod provisioning: STATION,
      STUDENT_ID, GATEWAY_URL, FGT_URL, FMG_URL, FAZ_URL, HANDOUT_URL
      (see README "Per-VM instance data").
  /etc/lab-host/secrets.env   root 0600, secrets only - STATION_KEY_SECRET
      (the station's virtual key), GATEWAY_KEY_ID (convenience display name).

Both are normally exported into the apply environment by sync.sh / apply.py.
Tasks must also work when run standalone, so lookups fall back to reading the
files directly. The golden rule is the same as for secrets: missing fields
make a task skip cleanly - never crash the sync. A visibly not-provisioned
desktop beats a silently wrong one.

No third-party imports anywhere in this package: the fallback path runs on a
bare python3.
"""
import os
import pwd
import shlex
import subprocess
from pathlib import Path

INSTANCE_FILE = Path("/etc/lab-host/instance.env")
SECRETS_FILE = Path("/etc/lab-host/secrets.env")
LIB_DIR = Path("/usr/local/lib/lab-host")
SHARE_DIR = Path("/usr/local/share/lab-host")
STATUS_DIR = Path("/var/lib/lab-host")

FORWARDER_PORT = 19090
PROVIDER_ID = "faig-roadshow-station"

# Station identity is data, never a second image (design §1.5): the badguy
# seat is this table plus its own key, nothing else.
STATION_THEMES = {
    "goodguy": {
        "bg_top": "#0e2a2f",
        "bg_bottom": "#071a1e",
        "accent": "#37d29c",
        "fg": "#e8f6f1",
        "muted": "#8fb8ad",
        "scenario": "sanctioned agent seat - governed and attributed",
    },
    "badguy": {
        "bg_top": "#2a0e0e",
        "bg_bottom": "#1a0707",
        "accent": "#ff5a36",
        "fg": "#f6e8e8",
        "muted": "#b88f88",
        "scenario": "shadow-AI station - this seat is the misbehaving caller",
    },
}
NEUTRAL_THEME = {
    "bg_top": "#23272b",
    "bg_bottom": "#141618",
    "accent": "#9aa7b0",
    "fg": "#e6eaee",
    "muted": "#8a959d",
    "scenario": "station not provisioned - write /etc/lab-host/instance.env",
}


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def rev() -> str:
    out = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"],
        cwd=repo_root(), capture_output=True, text=True,
    )
    return out.stdout.strip() or "unknown"


def read_env_file(path) -> dict:
    """Parse KEY=VALUE lines (comments, blanks and 'export ' prefixes ok)."""
    values = {}
    try:
        text = Path(path).read_text()
    except OSError:
        return values
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip().removeprefix("export ").strip()
        values[key] = value.strip()
    return values


# The lab image's own student. A lab that nobody was given yet still has the gateway address the image was saved with.
UNASSIGNED = "student00"
# What the lab controller works with when nobody ran a setup on it: it has no instance.env in the image.
CONTROLLER_DEFAULTS = {"LAB_DESKTOPS": "ws-goodguy=10.254.254.7 ws-badguy=10.254.254.6", "LAB_VERSION": "1.0.0"}


def _field(name, env_file):
    value = os.environ.get(name, "").strip()
    if value:
        return value
    return read_env_file(env_file).get(name, "").strip()


def instance_field(name: str) -> str:
    """Read one non-secret instance field (env first, then instance.env)."""
    if name == "GATEWAY_URL" and _field("STUDENT_ID", INSTANCE_FILE) == UNASSIGNED:
        return ""
    return _field(name, INSTANCE_FILE) or CONTROLLER_DEFAULTS.get(name, "")


def secret_field(name: str) -> str:
    """Read one secret field (env first, then secrets.env). Never printed."""
    return _field(name, SECRETS_FILE)


def instance() -> dict:
    """The whole instance.env picture, env-wins merged over the file."""
    merged = read_env_file(INSTANCE_FILE)
    for key in merged:
        env_value = os.environ.get(key, "").strip()
        if env_value:
            merged[key] = env_value
    for key in ("STATION", "STUDENT_ID", "GATEWAY_URL",
                "FGT_URL", "FMG_URL", "FAZ_URL", "HANDOUT_URL"):
        if not merged.get(key):
            merged[key] = os.environ.get(key, "").strip()
    if merged["STUDENT_ID"] == UNASSIGNED:
        merged["GATEWAY_URL"] = ""
    return merged


def station_theme(station: str) -> dict:
    return STATION_THEMES.get(station, NEUTRAL_THEME)


def student(inst: dict) -> str:
    """Whose lab this is, or "" while it is nobody's: every copy of the image starts the same."""
    name = inst.get("STUDENT_ID", "")
    return "" if name == UNASSIGNED else name


def key_name(inst: dict) -> str:
    """The station key's name on the gateway (display only, not the secret)."""
    if inst.get("STUDENT_ID") == UNASSIGNED:  # the image still has the name of an earlier student's key
        return ""
    for source in (os.environ.get("GATEWAY_KEY_ID", "").strip(),
                   read_env_file(SECRETS_FILE).get("GATEWAY_KEY_ID", ""),
                   read_env_file(INSTANCE_FILE).get("GATEWAY_KEY_ID", "")):
        if source.strip():
            return source.strip()
    station, student = inst.get("STATION", ""), inst.get("STUDENT_ID", "")
    if station and student:
        return f"{station}-{student}"
    return ""


def desktop_user():
    """The KasmVNC/XFCE desktop user as (name, home), or None.

    DESKTOP_USER=/etc/lab-host/instance.env wins if set; otherwise the first
    /home/<user> that owns an xfce4 config (the baked image has exactly one).
    """
    name = os.environ.get("DESKTOP_USER", "").strip() \
        or read_env_file(INSTANCE_FILE).get("DESKTOP_USER", "").strip()
    if name:
        try:
            return name, pwd.getpwnam(name).pw_dir
        except KeyError:
            return None
    home_base = Path("/home")
    if home_base.is_dir():
        for entry in sorted(home_base.iterdir()):
            if (entry / ".config" / "xfce4").is_dir():
                return entry.name, str(entry)
    return None


def xfconf_dir(home: str) -> Path:
    return Path(home) / ".config" / "xfce4" / "xfconf" / "xfce-perchannel-xml"


def chown(path, user: str) -> None:
    """Give a path the desktop user's ownership (root runs the tasks)."""
    if not user:
        return
    record = pwd.getpwnam(user)
    os.chown(path, record.pw_uid, record.pw_gid)


def write_if_different(path, content: str, mode: int = 0o644, owner: str = "") -> bool:
    """Write only when the content differs; returns True when it changed."""
    path = Path(path)
    if path.is_file() and path.read_text() == content:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    os.chmod(path, mode)
    if owner:
        chown(path, owner)
    return True


def sh(value: str) -> str:
    """Shell-quote a value for embedding in a sourced env file."""
    return shlex.quote(value or "")


def render_template(template: Path, subs: dict) -> str:
    """Render a repo template: '{{ KEY }}' placeholders, plain replace.

    Deliberately not jinja - the fallback path has no jinja2, and ansible
    reads the same templates for its native sections.
    """
    text = Path(template).read_text()
    for key, value in subs.items():
        text = text.replace("{{ " + key + " }}", value)
        text = text.replace("{{" + key + "}}", value)
    return text


def status_file(name: str, text: str) -> None:
    """Drop a small status note for the motd task and instructor checks."""
    STATUS_DIR.mkdir(parents=True, exist_ok=True)
    (STATUS_DIR / name).write_text(text)
