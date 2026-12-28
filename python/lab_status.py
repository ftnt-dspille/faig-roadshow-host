#!/usr/bin/env python3
"""The lab's health: checked by its own controller (svc-onboard), for its own devices only.

    lab_status.py check     sign in to every device with Ansible and write /var/lib/lab-host/status.json
    lab_status.py serve     the status page, its JSON and its buttons, on port 8080

    GET  /              the page
    GET  /status.json   the same as JSON (see build() for the format)
    POST /check         run the health check now
    POST /reset         forget the student's progress, for the next class in the same lab
    POST /update        look for a new released version of this repo and apply it here and on the desktops

Reading is open, for the instructor's page, so nothing secret or sensitive goes in. The buttons ask for the class
login of the lab's config backup (admin). Nothing here has a Fabric Studio or FortiAIGate login, and students can read
this machine, so none may be added.
"""
import base64
import hmac
import html
import json
import re
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "tasks")]
import _labhost as lab  # noqa: E402
import lab_play  # noqa: E402

STATUS = Path("/var/lib/lab-host/status.json")
SYNC = Path("/var/lib/lab-host/sync.json")
PROGRESS = Path("/var/lib/lab-host/progress.json")
SETUP_DONE = Path("/fabric/logs/onboard-done")
CONTROLLER = "svc-onboard"
PORT = 8080
ACTIONS = {"/check": "lab-status-check.service", "/update": "lab-update-all.service"}


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def load(text: str) -> dict:
    try:
        found = json.loads(text)
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def read(path: Path) -> dict:
    return load(path.read_text()) if path.is_file() else {}


def write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_suffix(".new")
    fresh.write_text(json.dumps(data, indent=1))
    fresh.replace(path)


def by_host(out: str) -> dict:
    """{host: {task name: result}} from Ansible's JSON output."""
    hosts: dict = {}
    for play in load(out[out.find("{"):] if "{" in out else "").get("plays", []):
        for task in play["tasks"]:
            for host, result in task["hosts"].items():
                hosts.setdefault(host, {})[task["task"]["name"]] = result
    return hosts


def fortinet(name: str, tasks: dict) -> dict:
    row = {"name": name, "ok": False, "licensed": None, "version": "", "why": ""}
    status = tasks.get("status", {})
    meta = status.get("meta") or {}
    if status.get("unreachable") or status.get("failed") or not meta:
        return row | {"why": "svc-onboard can't sign in to it"}
    if name == "fgt":
        row |= {"version": f"{meta.get('version', '')} build {meta.get('build', '')}"}
        vm = ((tasks.get("license", {}).get("meta") or {}).get("results") or {}).get("vm") or {}
        row["licensed"] = bool(vm.get("valid")) if "valid" in vm else None
    else:
        data = meta.get("response_data") or {}
        row |= {"version": data.get("Version", "").split(" ")[0],
                "licensed": data.get("License Status") == "Valid" if "License Status" in data else None}
    row["ok"] = row["licensed"] is True
    if not row["ok"]:
        row["why"] = "its license isn't valid" if row["licensed"] is False else "it didn't say whether it's licensed"
    return row


def desktop(name: str, tasks: dict) -> dict:
    row = {"name": name, "ok": False, "licensed": None, "version": "", "why": ""}
    if not tasks or any(t.get("unreachable") for t in tasks.values()):
        return row | {"why": "svc-onboard can't sign in to it"}
    if tasks.get("screen", {}).get("rc") != 0:
        return row | {"why": "its web desktop isn't running"}
    return row | {"ok": True}


def update(machine: str, sync: dict) -> dict:
    keys = ("ok", "branch", "commit", "applied_at", "checked_at", "reached_git", "why")
    row = {"machine": machine} | {k: sync.get(k) for k in keys}
    if not sync:
        row |= {"ok": False, "why": "it hasn't recorded an update yet"}
    return row


GENERATIVE_AI = "36"  # the FortiGate's application category
STEPS = (
    ("ai-block", "1", "Public AI sites are blocked on the FortiGate"),
    ("fgt-connector", "FortiGate connector", "FortiAIGate authorized the FortiGate"),
    ("py-venv", "Bonus Python", "The Python tools are installed on ws-badguy"),
    ("py-settings", "Bonus Python", "faig has its settings"),
    ("py-fixmes", "Bonus Python", "Every FIXME in the scripts is fixed"),
)


def blocks_ai(text: str) -> bool:
    """Whether the application list blocks Generative AI. An entry blocks unless it says otherwise."""
    for entry in re.findall(r"^\s+edit \d+\s*\n(.*?)^\s+next", text, re.M | re.S):
        category = re.search(r"^\s+set category (.+)$", entry, re.M)
        action = re.search(r"^\s+set action (\S+)", entry, re.M)
        if category and GENERATIVE_AI in category[1].split():
            return not action or action[1] == "block"
    return False


def reached(hosts: dict) -> set:
    """The steps that are true right now."""
    gate = (hosts.get("fgt", {}).get("progress", {}).get("stdout") or "").replace("\r", "")
    shown = {step for step in (hosts.get("ws-badguy", {}).get("progress", {}).get("stdout") or "").split()}
    if blocks_ai(gate.split("config system fortiaigate")[0]):
        shown.add("ai-block")
    connector = re.search(r"config system fortiaigate\n(.*?)\nend", gate, re.S)
    # The number of guardrails that it reads from the gateway: it gets them only once it's authorized.
    if connector and "set status enable" in connector[1] and re.search(r"\bcount: [1-9]", gate):
        shown.add("fgt-connector")
    return shown


def blocked_ai_at(hosts: dict, since: int) -> int | None:
    """When the FortiGate's own log shows the block going on, after `since`. The check runs every ten minutes, so it
    can miss a block that a student turns on and off again. Both times are in milliseconds since 1970."""
    log = hosts.get("fgt", {}).get("progress", {}).get("stdout") or ""
    times = [int(at[1]) // 1_000_000 for line in log.splitlines()
             if 'cfgpath="application.list"' in line and (at := re.search(r"\beventtime=(\d{19})\b", line))
             and re.search(rf"\bcategory\[[^\]]*\b{GENERATIVE_AI}\b", line) and not re.search(r"\baction\[(pass|reset)", line)]
    return min((t for t in times if t > since), default=None)


def progress(true_now: set, before: dict, student: str, hosts: dict | None = None) -> dict:
    """{step: first time seen}, for this student. A step stays done. Another student in the same lab starts again."""
    now = int(time.time() * 1000)
    same = before.get("student") == student
    seen = dict(before.get("seen", {})) if same else {}
    since = before.get("since", 0) if same else now  # the log can hold what an earlier student did
    at = blocked_ai_at(hosts or {}, since)
    if at:
        seen.setdefault("ai-block", at)
    for step, _, _ in STEPS:
        if step in true_now:
            seen.setdefault(step, now)
    return {"student": student, "since": since, "seen": seen}


def build(hosts: dict, seats: list, sync: dict, setup_done: bool, instance: dict, seen: dict) -> dict:
    """The JSON. The instructor's page reads it: keys may be added, but these stay. `ok` is true, false, or null when it
    isn't known. `time` is UTC; `when` is in milliseconds since 1970."""
    devices = [fortinet(n, hosts.get(n, {})) for n in ("fgt", "fmg", "faz")] + [desktop(n, hosts.get(n, {})) for n in seats]
    updates = [update(CONTROLLER, sync)] + [
        update(n, load(hosts.get(n, {}).get("status", {}).get("stdout") or "")) for n in seats]
    own = updates[0]
    for d in devices:
        d["state"] = "ok" if d["ok"] else d["why"]
    return {
        "student": instance.get("STUDENT_ID", ""),
        "login": instance.get("STUDENT_LOGIN", ""),
        "time": now(),
        "version": f"{own['commit'] or 'none yet'} ({'worked' if own['ok'] else own['why']})",
        "setup_done": setup_done,
        "ok": setup_done and all(d["ok"] for d in devices) and all(u["ok"] for u in updates),
        "devices": devices,
        "licenses": [{"device": d["name"], "state": "valid" if d["licensed"] else "not valid" if d["licensed"] is False else "unknown"}
                     for d in devices[:3]],
        "updates": updates,
        "progress": [{"name": i, "chapter": c, "label": n, "done": i in seen, "when": seen.get(i)} for i, c, n in STEPS],
    }


def check() -> int:
    seats = lab_play.desktops(lab.instance_field("LAB_DESKTOPS"))
    code, out = lab_play.play([HERE.parent / "ansible" / "lab-check.yml"], as_json=True, timeout=240)
    hosts, instance = by_host(out), lab.instance()
    done = progress(reached(hosts), read(PROGRESS), instance.get("STUDENT_ID", ""), hosts)
    status = build(hosts, list(seats), read(SYNC), SETUP_DONE.is_file(), instance, done["seen"])
    write(PROGRESS, done)
    write(STATUS, status)
    bad = [d["name"] for d in status["devices"] if not d["ok"]]
    print(f"lab_status: {'all good' if status['ok'] else 'not ready'} (ansible {code})" + (f"; look at {', '.join(bad)}" if bad else ""))
    return 0


def reset() -> None:
    """Forget the student's progress. A step that is still set up in the lab, such as a connector that is on, counts
    again at the next check: undo it there as well. The FortiGate's log counts from now on only."""
    subprocess.run(["systemctl", "stop", ACTIONS["/check"]], check=False)  # it would write the old record back
    write(PROGRESS, progress(set(), {}, lab.instance_field("STUDENT_ID")))
    status = read(STATUS)
    for step in status.get("progress", []):
        step.update(done=False, when=None)
    if status:
        write(STATUS, status)


def running() -> list:
    """Which of the buttons' jobs is busy right now."""
    busy = [a for a, unit in ACTIONS.items() if subprocess.run(
        ["systemctl", "is-active", unit], capture_output=True, text=True).stdout.strip() == "activating"]
    return [a.strip("/") for a in busy]


PAGE = """<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width">
<title>Lab status {lab}</title>{refresh}<style>body{{font:16px/1.5 sans-serif;max-width:60em;margin:2em auto;padding:0 1em}}
table{{border-collapse:collapse;width:100%;margin:1em 0 2em}}td,th{{text-align:left;padding:.5em;border-bottom:1px solid #8885}}
.good{{color:#17834f}}.bad{{color:#c22f1d;font-weight:bold}}form{{display:inline}}button{{padding:.5em 1em;margin-right:1em}}
:root{{color-scheme:light dark}}@media(prefers-color-scheme:dark){{.good{{color:#5fd39a}}.bad{{color:#ff8f7d}}}}</style>
<h1>Lab status {lab}</h1><p class="{cls}">{summary}</p><p>Last checked: {checked}. {busy}</p>
<form method=post action=check><button>Check again</button></form>
<form method=post action=update><button>Get lab updates</button></form>
<form method=post action=reset onsubmit="return confirm('Forget this student\'s progress?')"><button>Reset progress</button></form>
<h2>Devices</h2><table><tr><th>Device<th>Working<th>Licensed<th>Version{devices}</table>
<h2>Lab updates</h2><table><tr><th>Machine<th>Worked<th>Version<th>Applied{updates}</table>
<h2>Progress</h2><table><tr><th>Chapter<th>Step<th>Done{progress}</table></html>"""


def mark(value, why: str = "") -> str:
    if value is None:
        return f"<td>{html.escape(why) or '-'}"
    return f'<td class={"good" if value else "bad"}>{"Yes" if value else "No"}{": " + html.escape(why) if why else ""}'


def page(status: dict, busy: list) -> str:
    def text(value) -> str:
        return html.escape(str(value or "-"))
    ok = status.get("ok")
    summary = ("No check has finished yet." if not status else "Everything works." if ok
               else "The lab is still setting itself up." if not status.get("setup_done") else "Something needs attention.")
    return PAGE.format(
        lab=html.escape(status.get("student", "")), cls="good" if ok else "bad", summary=summary, checked=text(status.get("time")),
        refresh='<meta http-equiv=refresh content=10>' if busy or not status else "",
        busy="Working on it; this page refreshes by itself." if busy else "",
        devices="".join(f"<tr><td>{text(d['name'])}{mark(d['ok'], d['why'])}{mark(d['licensed'])}<td>{text(d['version'])}"
                        for d in status.get("devices", [])),
        updates="".join(f"<tr><td>{text(u['machine'])}{mark(u['ok'], u['why'] or '')}<td>{text(u['commit'])}<td>{text(u['applied_at'])}"
                        for u in status.get("updates", [])),
        progress="".join(f"<tr><td>{text(s['chapter'])}<td>{text(s['label'])}<td>{'Yes' if s['done'] else 'Not yet'}"
                         for s in status.get("progress", [])))


def allowed(header: str, password: str) -> bool:
    want = "Basic " + base64.b64encode(f"admin:{password}".encode()).decode()
    return bool(password) and hmac.compare_digest((header or "").encode(), want.encode())


class Handler(BaseHTTPRequestHandler):
    timeout = 20

    def reply(self, code: int, body: str = "", kind: str = "text/html", **headers) -> None:
        data = body.encode()
        self.send_response(code)
        for key, value in {"Content-Type": f"{kind}; charset=utf-8", "Content-Length": len(data), "Cache-Control": "no-store",
                           **{k.replace("_", "-"): v for k, v in headers.items()}}.items():
            self.send_header(key, str(value))
        self.end_headers()
        self.wfile.write(data)

    def signed_in(self) -> bool:
        if allowed(self.headers.get("Authorization", ""), lab_play.lab_env().get("FGT_PASSWORD", "")):
            return True
        self.reply(401, "Sign in with the class login.", WWW_Authenticate='Basic realm="Lab status"')
        return False

    def do_GET(self) -> None:
        status = read(STATUS)
        if self.path == "/status.json":
            self.reply(200, json.dumps(status | {"running": running()}), "application/json")
        elif self.path == "/":
            self.reply(200, page(status, running()))
        else:
            self.reply(404, "Not here")

    def do_POST(self) -> None:
        # Another site's page can't press the buttons with a browser that is signed in here.
        if self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin":
            self.reply(403, "Use the buttons on the status page.")
        elif self.signed_in():
            if self.path not in (*ACTIONS, "/reset"):
                self.reply(404, "Not here")
                return
            if self.path == "/reset":
                reset()
            subprocess.run(["systemctl", "start", "--no-block", ACTIONS.get(self.path, ACTIONS["/check"])], check=False)
            self.reply(303, Location="./")


def main() -> int:
    if sys.argv[1:] == ["check"]:
        return check()
    if sys.argv[1:] == ["serve"]:
        ThreadingHTTPServer(("", PORT), Handler).serve_forever()
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
