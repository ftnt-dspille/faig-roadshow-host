"""Offline tests: python3 -m unittest discover -s tests"""
import contextlib
import importlib.util
import io
import json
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
    def test_shape_firefox_accepts(self):
        policy = json.loads(load(REPO / "python/tasks/bookmarks.py").render(INSTANCE))["policies"]
        self.assertEqual(
            [(b["Title"], b["URL"], b["Placement"]) for b in policy["Bookmarks"]],
            [("FortiAIGate — goodguy", "https://gateway.example.com/ui", "toolbar"),
             ("FortiGate — goodguy", "https://pod.example.com:13002", "toolbar")])
        self.assertEqual(policy["Homepage"],
                         {"URL": INSTANCE["GATEWAY_URL"], "StartPage": "homepage"})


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

    def test_the_wallpaper_has_no_note_to_authors(self):
        self.assertNotIn("screenshot", (REPO / "templates" / "wallpaper.svg").read_text())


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
