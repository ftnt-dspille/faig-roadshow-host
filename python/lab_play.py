#!/usr/bin/env python3
"""Play Ansible against the lab's own devices, from the lab controller.

    lab_play.py <playbook.yml>        also plays ansible/lab-tasks/*.yml when the playbook is lab.yml

Addresses and logins are the config backup's: /fabric/app/onboard.env and /fabric/app/inventory.yml. The desktops are
LAB_DESKTOPS in /etc/lab-host/instance.env ("ws-goodguy=<address> ws-badguy=<address>"); their login is the class
password. Passwords go to Ansible through the environment, taken literally, and are removed from what is printed.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "tasks"))
import _labhost as lab

APP = Path("/fabric/app")
DESKTOP_VARS = """[desktops:vars]
ansible_user=root
ansible_password="{{ lookup('env', 'WS_PASSWORD') }}"
ansible_ssh_common_args="-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o PubkeyAuthentication=no"
"""


def unquote(value: str) -> str:
    return value[1:-1] if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'" else value


def lab_env() -> dict:
    env = {k: unquote(v) for k, v in lab.read_env_file(APP / "onboard.env").items()}
    env.setdefault("WS_PASSWORD", env.get("FGT_PASSWORD", ""))
    return env


def desktops(text: str) -> dict:
    return dict(item.split("=", 1) for item in text.split() if "=" in item)


def inventory(seats: dict) -> str:
    return "[desktops]\n" + "".join(f"{n} ansible_host={a}\n" for n, a in seats.items()) + DESKTOP_VARS


def play(playbooks: list, as_json: bool = False, timeout: int = 600) -> tuple[int, str]:
    """(exit code, output). Exit code 124 means that it took too long."""
    env = lab_env()
    hidden = [v for k, v in env.items() if k.endswith("_PASSWORD") and v]
    env = {**os.environ, "HOME": "/root", "ANSIBLE_NOCOLOR": "1", "ANSIBLE_TIMEOUT": "15", **env}
    if as_json:
        env["ANSIBLE_STDOUT_CALLBACK"] = "ansible.posix.json"
    with tempfile.NamedTemporaryFile("w", suffix=".ini") as seats:
        seats.write(inventory(desktops(lab.instance_field("LAB_DESKTOPS"))))
        seats.flush()
        try:
            run = subprocess.run(["ansible-playbook", "-i", str(APP / "inventory.yml"), "-i", seats.name, *map(str, playbooks)],
                                 cwd=APP, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
            code, out = run.returncode, run.stdout
        except subprocess.TimeoutExpired as late:
            code, out = 124, (late.stdout or b"").decode(errors="replace") if isinstance(late.stdout, bytes) else late.stdout or ""
    for secret in hidden:
        out = out.replace(secret, "***")
    return code, out


def main(playbook: Path) -> int:
    books = [playbook]
    if playbook.name == "lab.yml":
        books += sorted((playbook.parent / "lab-tasks").glob("*.yml"))
    code, out = play(books)
    print(out)
    return code


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1])))
