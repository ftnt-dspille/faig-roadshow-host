#!/usr/bin/env python3
"""Fallback applier when ansible is not installed.

Runs every script in python/tasks/ in name order. Each task must be
idempotent and must not require the network. A failing task aborts the run
(the sync wrapper logs it), so keep tasks defensive.
"""
import os
import runpy
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TASKS = os.path.join(HERE, "tasks")


def main() -> int:
    scripts = sorted(
        f for f in os.listdir(TASKS)
        if f.endswith(".py") and not f.startswith("_")
    ) if os.path.isdir(TASKS) else []
    for script in scripts:
        path = os.path.join(TASKS, script)
        print(f"apply.py: running {script}")
        runpy.run_path(path, run_name="__main__")
    print(f"apply.py: {len(scripts)} task(s) applied")
    return 0


if __name__ == "__main__":
    sys.exit(main())
