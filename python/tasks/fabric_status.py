#!/usr/bin/env python3
"""Example of the secrets contract: use secrets, never print them.

Writes a status file naming WHICH secret keys are present (names only, never
values). Real device/fabric work plugs in the same way: read os.environ, act,
stay idempotent, skip cleanly when a key is missing.
"""
from pathlib import Path
import os
import urllib.request
import ssl

STATUS = Path("/var/lib/lab-host/secrets-status.txt")

# Keys this task understands (extend as playbooks grow):
#   FS_HOST, FS_USER, FS_PASS  - Fabric Studio pod (HTTPS API + device logins)
INTERESTING = ("FS_HOST", "FS_USER", "FS_PASS")


def probe_fabric(host: str, user: str, password: str) -> str:
    """One unauthenticated reachability probe; no creds in the URL or output."""
    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        with urllib.request.urlopen(f"https://{host}/", timeout=8, context=ctx) as r:
            return f"reachable (HTTP {r.status})"
    except Exception as exc:  # noqa: BLE001 - status line only, never creds
        return f"unreachable ({type(exc).__name__})"


def main() -> int:
    present = [k for k in INTERESTING if os.environ.get(k)]
    lines = [f"secret keys present: {', '.join(present) or 'none'}"]
    if all(os.environ.get(k) for k in INTERESTING):
        verdict = probe_fabric(
            os.environ["FS_HOST"], os.environ["FS_USER"], os.environ["FS_PASS"]
        )
        lines.append(f"fabric studio {os.environ['FS_HOST']}: {verdict}")
    else:
        lines.append("fabric studio: skipped (secrets not on this machine)")
    STATUS.parent.mkdir(parents=True, exist_ok=True)
    STATUS.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
