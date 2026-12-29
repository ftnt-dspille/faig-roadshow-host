"""The gateway is taken out of the connector once, on a new lab only. Plays the real task against a stand-in for the FortiGate."""
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

PLAY = Path(__file__).resolve().parents[1] / "ansible/lab-tasks/10-connector-ready-at-first-setup.yml"
FORTIGATE = """#!/bin/sh
typed=$(cat)
[ -e {d}/down ] && exit 255
case "$typed" in *"set server"*) echo "$typed" | sed -n 's/.*set server "\\(.*\\)"/\\1/p' > {d}/server ;; esac
echo "Uptime: 0 days,  $(cat {d}/hours) hours,  5 minutes"
echo "gate # config system fortiaigate"
echo "    set status enable"
echo "    set server \\"$(cat {d}/server)\\""
echo "end"
"""


@unittest.skipUnless(shutil.which("ansible-playbook"), "needs ansible")
class ConnectorReady(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        gate = self.dir / "sshpass"
        gate.write_text(FORTIGATE.format(d=self.dir))
        gate.chmod(0o755)
        self.give("gateway.example.com")
        (self.dir / "done").touch()
        (self.dir / "hours").write_text("0")

    def play(self) -> int:
        names = {"marker": str(self.dir / "marker"), "setup_done": str(self.dir / "done"),
                 "ansible_python_interpreter": "{{ ansible_playbook_python }}"}
        hosts = "[fortigates]\nfgt ansible_host=gate ansible_user=u ansible_password=p\n"
        (self.dir / "hosts").write_text(hosts)
        return subprocess.run(["ansible-playbook", "-i", str(self.dir / "hosts"), "-e", json.dumps(names), str(PLAY)],
                              env={**os.environ, "PATH": f"{self.dir}:{os.environ['PATH']}"}, capture_output=True).returncode

    def give(self, server: str) -> None:
        (self.dir / "server").write_text(server)

    def server(self) -> str:
        return (self.dir / "server").read_text().strip()

    def test_a_new_lab_starts_without_a_gateway_and_a_student_keeps_theirs(self):
        self.assertEqual(self.play(), 0)
        self.assertEqual(self.server(), "not-set.invalid")
        self.give("student.example.com")
        self.assertEqual(self.play(), 0)
        self.assertEqual(self.server(), "student.example.com")

    def test_a_lab_already_in_use_is_left_alone(self):
        os.utime(self.dir / "done", (time.time() - 3600,) * 2)
        self.assertEqual(self.play(), 0)
        self.assertEqual(self.server(), "gateway.example.com")

    def test_a_new_controller_beside_an_older_fortigate_leaves_it_alone(self):
        (self.dir / "hours").write_text("9")
        self.assertEqual(self.play(), 0)
        self.assertEqual(self.server(), "gateway.example.com")

    def test_no_answer_is_tried_again(self):
        (self.dir / "down").touch()
        self.assertNotEqual(self.play(), 0)
        (self.dir / "down").unlink()
        self.assertEqual(self.play(), 0)
        self.assertEqual(self.server(), "not-set.invalid")


if __name__ == "__main__":
    unittest.main()
