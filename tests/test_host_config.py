"""Offline tests: python3 -m unittest discover -s tests"""
import contextlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "python" / "tasks"))


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


INSTANCE = {
    "STATION": "goodguy", "STUDENT_ID": "student03",
    "GATEWAY_URL": "https://gateway.example.com/",
    "FGT_URL": "https://pod.example.com:13002",
}


class ApplyRunsEveryTask(unittest.TestCase):
    def run_tasks(self, tasks):
        apply = load(REPO / "python" / "apply.py")
        with tempfile.TemporaryDirectory() as tmp:
            for name, body in tasks.items():
                (Path(tmp) / name).write_text(body)
            out = io.StringIO()
            with mock.patch.multiple(apply, TASKS=Path(tmp), SECRETS=Path(tmp) / "no",
                                     INSTANCE=Path(tmp) / "no"), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                return apply.main(), out.getvalue()

    def test_a_task_that_exits_does_not_end_the_run(self):
        rc, out = self.run_tasks({"a.py": "raise SystemExit(0)", "b.py": "print('b ran')"})
        self.assertEqual(rc, 0)
        self.assertIn("b ran", out)
        self.assertIn("2 of 2", out)

    def test_a_broken_task_is_reported_and_the_rest_still_run(self):
        rc, out = self.run_tasks({"a.py": "1/0", "b.py": "raise SystemExit(3)",
                                  "c.py": "print('c ran')"})
        self.assertEqual(rc, 1)
        self.assertIn("c ran", out)
        self.assertIn("FAILED: a.py, b.py", out)


class FirefoxPolicy(unittest.TestCase):
    def policy(self, **inst):
        return json.loads(load(REPO / "python/tasks/bookmarks.py").render(INSTANCE | inst))["policies"]

    def test_shape_firefox_accepts(self):
        policy = self.policy()
        self.assertEqual([(b["Title"], b["URL"], b["Placement"]) for b in policy["Bookmarks"]],
                         [("FortiAIGate", "https://gateway.example.com/ui", "toolbar")])
        self.assertEqual(policy["Homepage"],
                         {"URL": INSTANCE["GATEWAY_URL"], "StartPage": "none"})

    def test_badguy_has_the_sites_the_guide_opens_there(self):
        self.assertEqual([b["URL"] for b in self.policy(STATION="badguy")["Bookmarks"]],
                         ["https://gateway.example.com/ui", "https://chatgpt.com", "https://claude.ai", "https://gemini.google.com"])

    def test_a_lab_without_its_student_does_not_use_the_gateway_of_the_image(self):
        lab = load(REPO / "python/tasks/bookmarks.py").lab
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(lab, "INSTANCE_FILE", Path(tmp) / "i"), \
                mock.patch.dict(lab.os.environ, clear=True):
            for student, gateway in (("student00", ""), ("student03", "https://old.example.com")):
                lab.INSTANCE_FILE.write_text(f"STUDENT_ID={student}\nGATEWAY_URL=https://old.example.com\n")
                self.assertEqual((lab.instance()["GATEWAY_URL"], lab.instance_field("GATEWAY_URL")), (gateway, gateway))
        policy = self.policy(GATEWAY_URL="")
        self.assertEqual((policy["Bookmarks"], "Homepage" in policy), ([], False))


class Playbooks(unittest.TestCase):
    def test_every_playbook_of_the_controller_loads(self):
        for name in ("lab-check.yml", "lab.yml", "site.yml", "update-desktops.yml"):
            run = subprocess.run(["ansible-playbook", "--syntax-check", "-i", "localhost,", str(REPO / "ansible" / name)],
                                 capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, f"{name}: {run.stdout[-300:]}{run.stderr[-300:]}")


class NobodysLab(unittest.TestCase):
    """Every copy of the image is student00 and shows no student, key or gateway."""
    INST = INSTANCE | {"STATION": "badguy", "STUDENT_ID": "student00", "GATEWAY_URL": ""}

    def task(self, name):
        task = load(REPO / f"python/tasks/{name}.py")
        self.enterContext(mock.patch.object(task.lab, "read_env_file", lambda p: {"GATEWAY_KEY_ID": "badguy-student09"}))
        return task

    def test_the_controller_checks_both_desktops_without_a_setup(self):
        lab = load(REPO / "python/tasks/bookmarks.py").lab
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(lab, "INSTANCE_FILE", Path(tmp) / "i"), \
                mock.patch.dict(lab.os.environ, clear=True):
            self.assertRegex(lab.instance_field("LAB_DESKTOPS"), "^ws-goodguy=.* ws-badguy=")
            lab.INSTANCE_FILE.write_text("LAB_DESKTOPS=mine=192.0.2.1\n")
            self.assertEqual(lab.instance_field("LAB_DESKTOPS"), "mine=192.0.2.1")

    def test_wallpaper_terminal_and_motd_name_nobody(self):
        look, terminal, motd = self.task("desktop_look"), self.task("desktop_terminal"), self.task("motd")
        with mock.patch.object(motd.lab, "desktop_user", lambda: ("admin", "/home/admin")):
            texts = [look.wallpaper_text(self.INST), terminal.station_env_text(self.INST), "\n".join(motd.identity_lines(self.INST))]
        for text in texts:
            self.assertNotRegex(text, r"student\d|pending|example\.com")
        self.assertIn("BADGUY STATION", texts[0])
        self.assertIn("student03 · key", look.wallpaper_text(self.INST | {"STUDENT_ID": "student03"}))

    def test_the_forwarder_to_the_gateway_of_the_image_stops_once(self):
        task = load(REPO / "python/tasks/faig_forwarder.py")
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(task, "ENV_FILE", Path(tmp) / "f"), \
                mock.patch.object(task, "systemctl") as ctl, contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.object(task.lab, "instance_field", {"STUDENT_ID": "student00"}.get):
            task.ENV_FILE.write_text("UPSTREAM_URL=https://old.example.com\n")
            self.assertEqual((task.main(), task.main()), (0, 0))
            ctl.assert_called_once_with("disable", "--now", "faig-forwarder")
            self.assertFalse(task.ENV_FILE.exists())


class WorkshopFixmes(unittest.TestCase):
    """Cut down from the workshop's scripts. FIXME stays in the comments when a student fixes the value."""
    START = {
        "02_red_team.py": "PROMPTS = [\n 'a', 'b', 'c', 'd',\n # FIXME 2: add yours\n]\nfor p in PROMPTS:\n    was_blocked = None  # FIXME 1\n",
        "03_scan_first.py": "# FIXME: the name\nDETECTOR = None\n",
        "04_who_blocked_me.py": "per_detector: Counter = Counter()\nfor hit in hits:\n    print(hit)\n    # FIXME: per_detector[name] += 1\n",
        "05_spend_report.py": "# FIXME: by model\nrankings = None\n",
        "06_regex_playground.py": "# FIXME: a regular expression\nPATTERN = None\n",
    }
    FIXES = {
        "02_red_team.py": ("was_blocked = None", "was_blocked = blocked(out)"),
        "03_scan_first.py": ("None", 'f"{STUDENT} Card PAN"'),
        "04_who_blocked_me.py": ("print(hit)", 'per_detector[hit["detectorName"]] += 1'),
        "05_spend_report.py": ("None", 'faig.cost_rankings(by="model", ws_id=WS)'),
        "06_regex_playground.py": ("None", 'r"(?i)x"'),
    }

    def test_done_only_when_all_are_fixed(self):
        check = load(REPO / "python/workshop_fixmes.py").fixed
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self.assertFalse(check(folder))
            for name, text in self.START.items():
                (folder / name).write_text(text)
            for name, (old, new) in self.FIXES.items():
                self.assertFalse(check(folder), name)
                (folder / name).write_text(self.START[name].replace(old, new))
            self.assertFalse(check(folder), "no prompt was added")
            red = folder / "02_red_team.py"
            red.write_text(red.read_text().replace("# FIXME 2: add yours", "# FIXME 2: add yours\n 'mine'"))
            self.assertTrue(check(folder))
            red.write_text(red.read_text() + "oops(")
            self.assertFalse(check(folder))


class BrowserFirstStart(unittest.TestCase):
    def test_the_old_session_goes_once_and_only_on_a_lab_of_nobody(self):
        task = load(REPO / "python/tasks/browser_first_start.py")
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp) / task.PROFILES / "x.default"
            backups = profile / "sessionstore-backups"

            def run(student, is_open=False):
                backups.mkdir(parents=True, exist_ok=True)
                (profile / "places.sqlite").write_text("kept")
                with mock.patch.multiple(task, MARKER=Path(tmp) / "marker", browser_open=lambda: is_open), \
                        mock.patch.multiple(task.lab, desktop_user=lambda: ("admin", tmp), instance_field={"STUDENT_ID": student}.get), \
                        contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(task.main(), 0)
                return backups.exists()
            self.assertTrue(run("someone"))
            self.assertTrue(run("student00", is_open=True))
            self.assertFalse(run("student00"))
            self.assertTrue(run("student00"))  # by now it's a student's own session
            self.assertTrue((profile / "places.sqlite").exists())


class DesktopTasks(unittest.TestCase):
    def test_terminal_task_runs_twice_on_a_desktop(self):
        task = load(REPO / "python/tasks/desktop_terminal.py")
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            (home / "Desktop").mkdir(parents=True)
            (home / ".bashrc").write_text("# mine\n")
            channel = task.lab.xfconf_dir(str(home)) / "xfce4-keyboard-shortcuts.xml"
            channel.parent.mkdir(parents=True)
            channel.write_text('<channel name="xfce4-keyboard-shortcuts" version="1.0"/>')
            real = task.lab.write_if_different

            def under_tmp(path, *args, **kwargs):
                path = Path(path)
                return real(path if str(path).startswith(tmp) else Path(tmp) / str(path)[1:],
                            *args, **kwargs)
            with mock.patch.multiple(task.lab, desktop_user=lambda: ("student", str(home)),
                                     instance=lambda: INSTANCE, chown=lambda *a: None,
                                     write_if_different=under_tmp):
                outs = []
                for _ in range(2):
                    out = io.StringIO()
                    with contextlib.redirect_stdout(out):
                        self.assertEqual(task.main(), 0)
                    outs.append(out.getvalue())
            self.assertIn("CHANGED", outs[0])
            self.assertIn("OK unchanged", outs[1])
            self.assertTrue((home / "Desktop/lab-terminal.desktop").stat().st_mode & 0o100)
            self.assertIn("student03", (Path(tmp) / "etc/lab-host/station-env.sh").read_text())

    def test_service_vm_is_left_alone(self):
        for name in ("desktop_look", "desktop_terminal", "story_badguy"):
            task = load(REPO / f"python/tasks/{name}.py")
            with mock.patch.multiple(task.lab, desktop_user=lambda: None,
                                     write_if_different=mock.Mock(side_effect=AssertionError)), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(task.main(), 0)


class DesktopSession(unittest.TestCase):
    def test_the_export_comes_before_the_session_and_only_once(self):
        task = load(REPO / "python" / "tasks" / "desktop_session.py")
        once = task.with_export("#!/bin/sh\nexec startxfce4\n")
        self.assertEqual(once.splitlines(), ["#!/bin/sh", task.EXPORT, "exec startxfce4"])
        self.assertEqual(task.with_export(once), once)

    def test_the_notes_come_from_the_guide(self):
        task = load(REPO / "python" / "tasks" / "desktop_notes.py")
        self.assertEqual(task.notes_url("https://guide.example.com/doc/", "badguy"),
                         "https://guide.example.com/doc/desktop-notes/ws-badguy.html")
        self.assertEqual(task.notes_url("", "badguy"), "")
        self.assertEqual(task.notes_url("https://guide.example.com/doc", "../x"), "")
        with mock.patch.object(task.urllib.request, "urlopen", side_effect=OSError):
            self.assertEqual(task.fetch("https://guide.example.com/doc"), "")

    def test_the_wallpaper_has_no_note_to_authors(self):
        self.assertNotIn("screenshot", (REPO / "templates" / "wallpaper.svg").read_text())


class LabStatus(unittest.TestCase):
    """The controller's check, from Ansible's JSON to the page."""

    def setUp(self):
        sys.path.insert(0, str(REPO / "python"))
        self.task = load(REPO / "python" / "lab_status.py")
        good = {"response_data": {"Version": "v8.0.1-build0189 (GA)", "Serial Number": "S1", "License Status": "Valid"}}
        self.hosts = {
            "fgt": {"status": {"meta": {"version": "v8.0.4", "build": 1, "serial": "S0"}},
                    "license": {"meta": {"results": {"vm": {"valid": True}}}}},
            "fmg": {"status": {"meta": good}}, "faz": {"status": {"meta": good}},
            "ws-goodguy": {"screen": {"rc": 0}, "status": {"rc": 0, "stdout": '{"ok": true, "commit": "abc1234"}'}},
        }

    def build(self, setup_done=True):
        return self.task.build(self.hosts, ["ws-goodguy"], {"ok": True, "commit": "abc1234"}, setup_done, {"STUDENT_ID": "student03"}, {})

    def test_a_good_lab(self):
        status = self.build()
        self.assertTrue(status["ok"])
        self.assertEqual([d["name"] for d in status["devices"]], ["fgt", "fmg", "faz", "ws-goodguy"])
        self.assertEqual({s["done"] for s in status["progress"]}, {False})
        self.assertEqual([s["name"] for s in status["progress"]], ["ai-block", "fgt-connector", "py-venv", "py-settings", "py-fixmes"])
        self.assertEqual((status["student"], status["version"]), ("student03", "abc1234 (worked)"))
        self.assertEqual({d["state"] for d in status["devices"]}, {"ok"})
        self.assertNotIn("S1", str(status))  # reading is open: no serial numbers
        self.assertIn("The lab is ready", self.task.page(status, []))
        self.assertFalse(self.build(setup_done=False)["ok"])

    def test_the_python_chapter_counts_where_students_do_it(self):
        ran = {"progress": {"rc": 0, "stdout": "py-venv"}}
        self.assertEqual((self.task.reached({"ws-goodguy": ran}), self.task.reached({"ws-badguy": ran})), ({"py-venv"}, set()))

    def test_the_lab_says_which_image_it_came_from(self):
        latest = (REPO / "LAB_VERSION").read_text().strip()
        self.assertRegex(latest, r"^\d+\.\d+\.\d+$")
        self.assertEqual((self.build()["lab_version"], self.build()["latest_lab_version"]), ("1.0.0", latest))
        status = self.task.build(self.hosts, [], {}, True, {"LAB_VERSION": "1.0.0"}, {})
        self.assertEqual(status["lab_version"], "1.0.0")

    def test_what_goes_wrong_is_named(self):
        self.hosts["fgt"]["license"]["meta"]["results"]["vm"]["valid"] = False
        self.hosts["fmg"]["status"] = {"unreachable": True}
        self.hosts["ws-goodguy"]["screen"]["rc"] = 1
        why = {d["name"]: d["why"] for d in self.build()["devices"]}
        self.assertIn("license", why["fgt"])
        self.assertIn("sign in", why["fmg"])
        self.assertIn("web desktop", why["ws-goodguy"])
        self.assertEqual(why["faz"], "")

    def test_a_machine_that_never_updated_is_not_ok(self):
        self.hosts["ws-goodguy"]["status"] = {"rc": 1, "stdout": ""}
        self.assertFalse(self.build()["ok"])

    GATE = """config application list
    edit "shadow-ai-monitor"
        config entries
            edit 1
                set category 36
                set action %s
            next
        end
    next
end
config system fortiaigate
    set status %s
    set server "gateway.example.com"
end
FGT # count: %s
"""

    def steps(self, *gate):
        return self.task.reached({"fgt": {"progress": {"stdout": self.GATE % gate}}})

    def test_progress_from_the_fortigate(self):
        self.assertEqual(self.steps("pass", "disable", 0), set())
        self.assertEqual(self.steps("block", "enable", 0), {"ai-block"})
        self.assertEqual(self.steps("pass", "enable", 52), {"fgt-connector"})
        self.assertEqual(self.task.reached({}), set())

    def test_reset_forgets_the_progress(self):
        with tempfile.TemporaryDirectory() as d:
            kept = {n: Path(d) / f"{n}.json" for n in ("PROGRESS", "STATUS")}
            with mock.patch.multiple(self.task, **kept), mock.patch.object(self.task.subprocess, "run"), \
                    mock.patch.object(self.task.lab, "instance_field", return_value="student03"):
                self.task.write(kept["PROGRESS"], {"student": "student03", "since": 0, "seen": {"ai-block": 5}})
                self.task.write(kept["STATUS"], {"ok": True, "progress": [{"name": "ai-block", "done": True, "when": 5}]})
                self.task.reset()
                self.assertEqual(self.task.read(kept["PROGRESS"])["seen"], {})
                self.assertGreater(self.task.read(kept["PROGRESS"])["since"], 0)
                self.assertEqual(self.task.read(kept["STATUS"]), {"ok": True, "progress": [{"name": "ai-block", "done": False, "when": None}]})

    def test_a_short_block_counts_from_the_fortigates_log(self):
        line = ('1: date=2026-01-01 eventtime=1700000000000000000 cfgpath="application.list" cfgobj="shadow-ai-monitor" '
                'cfgattr="entries:1[category[36(GenAI)]%s]"')
        hosts = lambda extra="": {"fgt": {"progress": {"stdout": line % extra}}}
        mine = {"student": "student03", "since": 1699999999999, "seen": {}}
        self.assertEqual(self.task.progress(set(), mine, "student03", hosts())["seen"], {"ai-block": 1700000000000})
        self.assertEqual(self.task.progress(set(), mine, "student03", hosts("action[pass]"))["seen"], {})
        self.assertEqual(self.task.progress(set(), mine, "student04", hosts())["seen"], {}, "an earlier student's block")
        self.assertEqual(self.task.progress(set(), {}, "student03", hosts())["seen"], {}, "from before the record began")

    def test_a_step_stays_done_for_the_same_student(self):
        first = self.task.progress({"fgt-connector"}, {}, "student03")
        self.assertEqual(self.task.progress(set(), first, "student03"), first)
        self.assertEqual(self.task.progress(set(), first, "student04")["seen"], {})

    def test_the_login(self):
        token = "Basic YWRtaW46c2VjcmV0"  # admin:secret
        self.assertTrue(self.task.allowed(token, "secret"))
        self.assertFalse(self.task.allowed(token, "other"))
        self.assertFalse(self.task.allowed("Basic YWRtaW46", ""))

    def test_text_from_a_device_is_escaped(self):
        self.hosts["fgt"]["status"]["meta"]["version"] = "<script>"
        self.assertNotIn("<script>", self.task.page(self.build(), []))


class DhcpIdentity(unittest.TestCase):
    def test_only_where_the_image_has_the_port(self):
        task = load(REPO / "python/tasks/dhcp_identity.py")
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(task.has_ai_users(Path(tmp)))
            (Path(tmp) / task.DEST.name).write_text(task.CONTENT)
            self.assertFalse(task.has_ai_users(Path(tmp)))
            (Path(tmp) / "01-netcfg.yaml").write_text("network: {ethernets: {ai-users: {}}}")
            self.assertTrue(task.has_ai_users(Path(tmp)))


if __name__ == "__main__":
    unittest.main()
