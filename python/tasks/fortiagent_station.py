#!/usr/bin/env python3
"""FortiAgent station identity: provider + station key via the engine API
(design §1.4), following the proven runbook in PLAN-fortiagent-pivot.md.

Why pre-inject instead of letting students paste: the station key is the
seat's identity for the whole day (ch3 registry, ch5 revoke, capstone
attribution). Pasting is taught in ch0/ch1 with the student's OWN key; the
stations must start governed or half the class starts with someone else's key
in their clipboard history.

Proven engine-API path (bearer token + port from the desktop user's
~/.config/ftnt-ai-agent-harness/engine/runtime.json):

  1. ensure third-party inference consent - version read live, never
     hardcoded (the PUT error names the current consentVersion; F-A: this
     toggles the built-in Fortinet connectors off, which is intended here)
  2. ensure provider PROVIDER_ID (openai-compatible) pointing at the
     localhost forwarder, carrying the station key from secrets.env
  3. discover the models the key may call, select the class model

Idempotent by comparing desired state; the secret is never printed or logged.
The BYOD key is deliberately NOT handled here - it never exists on the pod
(design §1.6); the student's handout owns that flow.

NEEDS-EXPLORE (flagged in the design doc): the engine's exact first-run state
on the KasmVNC image, and whether the class model must be pinned by name
(FAIG_CLASS_MODEL env overrides the first discovered model).
"""
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _labhost as lab

RUNTIME_RELATIVE = ".config/ftnt-ai-agent-harness/engine/runtime.json"


def engine_base() -> str | None:
    """The local engine API base URL, or None when it is not initialized."""
    user = lab.desktop_user()
    if not user:
        return None
    runtime = Path(user[1]) / RUNTIME_RELATIVE
    if not runtime.is_file():
        return None
    try:
        state = json.loads(runtime.read_text())
        host = state.get("host", "127.0.0.1")
        port, token = state.get("port"), state.get("token")
    except (OSError, ValueError):
        return None
    if not port or not token:
        return None
    return f"http://{host}:{port}"


class Engine:
    def __init__(self, base: str, token: str):
        self.base = base
        self.token = token

    def call(self, method: str, path: str, body: dict | None = None,
             tries: int = 2) -> tuple[int, dict | str]:
        request = urllib.request.Request(
            self.base + path,
            data=json.dumps(body).encode() if body is not None else None,
            method=method,
            headers={"Authorization": f"Bearer {self.token}",
                     "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                text = response.read().decode(errors="replace")
                status = response.status
        except urllib.error.HTTPError as exc:
            text = exc.read().decode(errors="replace")
            status = exc.code
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            if tries > 1:
                time.sleep(2)
                return self.call(method, path, body, tries - 1)
            return 0, str(exc)
        try:
            return status, json.loads(text)
        except ValueError:
            return status, text


def ensure_consent(engine: Engine) -> str:
    """Enable third-party inference; consent version read live, never set."""
    status, body = engine.call("PUT", "/v1/config/inference-policy/third-party",
                               {"enabled": True})
    if 200 <= status < 300:
        return "consent enabled"
    needle = json.dumps(body) if not isinstance(body, str) else body
    digits = "".join(ch for ch in needle if ch.isdigit())
    if status and digits:
        status, body = engine.call(
            "PUT", "/v1/config/inference-policy/third-party",
            {"enabled": True, "consentVersion": int(digits)})
        if 200 <= status < 300:
            return f"consent enabled (version {digits} read live)"
    raise RuntimeError(f"consent PUT failed: HTTP {status}: {needle[:200]}")


def merge_provider(existing: list, desired: dict) -> tuple[list, bool]:
    """Return the new provider list and whether anything changed."""
    out, changed, replaced = [], False, False
    for provider in existing:
        if provider.get("id") == desired["id"]:
            merged = dict(provider)
            merged.update({k: v for k, v in desired.items() if v != []})
            out.append(merged)
            replaced = True
            changed = changed or merged != provider
        else:
            out.append(provider)
    if not replaced:
        out.append(desired)
        changed = True
    return out, changed


def main() -> int:
    try:
        return _apply()
    except Exception as exc:  # a broken engine must not break the sync
        print(f"fortiagent_station: OK injection failed ({exc}); "
              "skipped this run - rerun lab-sync after fixing")
        return 0


def _apply() -> int:
    inst = lab.instance()
    station, student = inst.get("STATION", ""), inst.get("STUDENT_ID", "")
    secret = lab.secret_field("STATION_KEY_SECRET")
    if not (station and student and secret):
        print("fortiagent_station: OK missing STATION/STUDENT_ID/"
              "STATION_KEY_SECRET; station key injection skipped")
        return 0
    base = engine_base()
    if base is None:
        print("fortiagent_station: OK FortiAgent engine not initialized on "
              "this image yet (no engine/runtime.json for the desktop user); "
              "injection skipped")
        return 0
    token = json.loads((Path(lab.desktop_user()[1]) / RUNTIME_RELATIVE)
                       .read_text())["token"]
    engine = Engine(base, token)
    notes, changed = [], []

    notes.append(ensure_consent(engine))
    changed.append("consent")

    forwarder_port = lab.read_env_file("/etc/lab-host/forwarder.env") \
        .get("LISTEN_PORT", str(lab.FORWARDER_PORT))
    provider_url = f"http://127.0.0.1:{forwarder_port}/ai/openai/v1"
    status, config = engine.call("GET", "/v1/config/model")
    providers = config.get("providers", []) if isinstance(config, dict) else []
    desired = {"id": lab.PROVIDER_ID, "kind": "openai-compatible",
               "baseURL": provider_url, "enabled": True,
               "models": next((p.get("models", []) for p in providers
                               if p.get("id") == lab.PROVIDER_ID), [])}
    new_providers, provider_changed = merge_provider(providers, desired)
    if provider_changed:
        status, _ = engine.call("PUT", "/v1/config/model",
                                {"providers": new_providers})
        if not 200 <= status < 300:
            raise RuntimeError(f"provider PUT failed: HTTP {status}")
        changed.append(f"provider {lab.PROVIDER_ID} -> {provider_url}")

    status, _ = engine.call("PUT", f"/v1/config/secrets/provider/{lab.PROVIDER_ID}",
                            {"apiKey": secret})
    if not 200 <= status < 300:
        raise RuntimeError(f"secret PUT failed: HTTP {status}")
    notes.append("station key set (secret never printed)")

    if not desired["models"]:
        status, found = engine.call(
            "POST", "/v1/config/model/discover-models",
            {"providerId": lab.PROVIDER_ID})
        models = found.get("models", []) if isinstance(found, dict) else found
        models = models if isinstance(models, list) else []
        if models:
            listed = [{"id": m.get("id", str(m)), "tools": True}
                      for m in models[:10]]
            new_providers, _ = merge_provider(
                new_providers, {**desired, "models": listed})
            status, _ = engine.call("PUT", "/v1/config/model",
                                    {"providers": new_providers})
            if not 200 <= status < 300:
                raise RuntimeError(f"model list PUT failed: HTTP {status}")
            changed.append(f"{len(listed)} model(s) discovered")
        else:
            notes.append("discovery found no models (model left unselected)")

    chosen = lab.instance_field("FAIG_CLASS_MODEL")
    if not chosen:
        for provider in new_providers:
            if provider.get("id") == lab.PROVIDER_ID:
                chosen = next((m.get("id") for m in provider.get("models", [])
                               if m.get("id")), "")
                break
    if chosen:
        status, _ = engine.call("POST", "/v1/config/model/selected",
                                {"providerID": lab.PROVIDER_ID,
                                 "modelID": chosen})
        if 200 <= status < 300:
            changed.append(f"model selected: {chosen}")
        else:
            notes.append(f"model select failed (HTTP {status}); provider ready")

    lab.status_file(
        "fortiagent-status.txt",
        f"provider {lab.PROVIDER_ID} on {provider_url}; "
        f"key name {lab.key_name(inst)}; " + "; ".join(notes + changed) + "\n")
    state = "CHANGED " + ", ".join(changed) if changed else "OK unchanged"
    extra = "; ".join(notes)
    print(f"fortiagent_station: {state}" + (f" ({extra})" if extra else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
