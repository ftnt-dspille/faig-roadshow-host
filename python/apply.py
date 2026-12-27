#!/usr/bin/env python3
"""Fallback applier when ansible is not installed (or as the default path).

Per-VM data: if /etc/lab-host/secrets.env exists it is loaded into os.environ
before tasks run (KEY=VALUE lines, parsed literally); /etc/lab-host/instance.env
(the non-secret twin: STATION, STUDENT_ID, GATEWAY_URL, ...) is loaded the
same way. Tasks read these via the helpers in tasks/_labhost.py and must never
print secret values.

Runs every script in python/tasks/ in name order. Each task must be
idempotent and tolerant of missing data (skip, don't crash).
"""
import os
import runpy
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
TASKS = HERE / "tasks"
SECRETS = Path("/etc/lab-host/secrets.env")
INSTANCE = Path("/etc/lab-host/instance.env")


def load_env_file(path: Path) -> int:
    """Load a KEY=VALUE file into the environment; returns key count."""
    if not path.is_file():
        return 0
    loaded = 0
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip().removeprefix("export ").strip()
        os.environ[key] = value.strip()
        loaded += 1
    return loaded


def main() -> int:
    n_secrets = load_env_file(SECRETS)
    if n_secrets:
        print(f"apply.py: {n_secrets} secret key(s) loaded from {SECRETS}")
    else:
        print(f"apply.py: no secrets file at {SECRETS} (tasks that need one will skip)")
    n_instance = load_env_file(INSTANCE)
    if n_instance:
        print(f"apply.py: {n_instance} instance key(s) loaded from {INSTANCE}")
    else:
        print(f"apply.py: no instance file at {INSTANCE} "
              "(tasks skip cleanly; the motd says 'not provisioned')")
    scripts = sorted(
        f for f in os.listdir(TASKS)
        if f.endswith(".py") and not f.startswith("_")
    ) if TASKS.is_dir() else []
    failed = []
    for script in scripts:
        print(f"apply.py: running {script}", flush=True)
        # Tasks end with "raise SystemExit(main())". Catch it, or the first
        # task ends the whole run and the rest never apply.
        try:
            runpy.run_path(str(TASKS / script), run_name="__main__")
        except SystemExit as exc:
            if exc.code not in (None, 0):
                failed.append(script)
        except Exception:  # one broken task must not stop the others
            traceback.print_exc()
            failed.append(script)
    print(f"apply.py: {len(scripts) - len(failed)} of {len(scripts)} task(s) applied"
          + (f"; FAILED: {', '.join(failed)}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
