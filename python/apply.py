#!/usr/bin/env python3
"""Fallback applier when ansible is not installed (or as the default path).

Secrets: if /etc/lab-host/secrets.env exists it is loaded into os.environ
before tasks run (KEY=VALUE lines, parsed literally). Tasks read secrets with
os.environ and must never print values.

Runs every script in python/tasks/ in name order. Each task must be
idempotent and tolerant of missing secrets (skip, don't crash).
"""
import os
import runpy
import sys
from pathlib import Path
from shlex import quote

HERE = Path(__file__).resolve().parent
TASKS = HERE / "tasks"
SECRETS = Path("/etc/lab-host/secrets.env")


def load_secrets() -> int:
    """Load the local secrets file into the environment; returns key count."""
    if not SECRETS.is_file():
        return 0
    loaded = 0
    for line in SECRETS.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip().removeprefix("export ").strip()
        os.environ[key] = value.strip()
        loaded += 1
    return loaded


def main() -> int:
    n_secrets = load_secrets()
    if n_secrets:
        print(f"apply.py: {n_secrets} secret key(s) loaded from {SECRETS}")
    else:
        print(f"apply.py: no secrets file at {SECRETS} (tasks that need one will skip)")
    scripts = sorted(
        f for f in os.listdir(TASKS)
        if f.endswith(".py") and not f.startswith("_")
    ) if TASKS.is_dir() else []
    for script in scripts:
        print(f"apply.py: running {script}")
        runpy.run_path(str(TASKS / script), run_name="__main__")
    print(f"apply.py: {len(scripts)} task(s) applied")
    return 0


if __name__ == "__main__":
    sys.exit(main())
