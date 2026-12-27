#!/usr/bin/env python3
"""Firefox policies.json: bookmarks bar + first-run kill, rendered at every
boot from the repo's bookmark list plus this VM's instance.env (design §1.3).

The mechanism is the point: repo list + per-VM instance data -> rendered
policy, so a pod URL fix is a lab-sync run, not a rebuild. Bookmarks whose
instance field is missing are dropped; with no instance data at all the task
skips and leaves any existing policy alone.

Firefox reads /etc/firefox/policies/policies.json. The image runs the snap
build, which honors this path; verified on first rollout (ROLLOUT.md).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _labhost as lab

DEST = Path("/etc/firefox/policies/policies.json")
BOOKMARKS = lab.repo_root() / "templates" / "firefox-bookmarks.json"
URL_FIELDS = ("GATEWAY_URL", "FGT_URL", "FMG_URL", "FAZ_URL", "HANDOUT_URL")


def build_bookmarks(specs: list, station: str) -> list:
    out = []
    for spec in specs:
        field = spec.get("field")
        if not field:
            continue
        url = (spec.get("instance") or {}).get(field, "")
        if not url:
            continue
        title = spec["title"].replace("{{ STATION }}", station)
        out.append({"Title": title, "URL": url.rstrip("/") + spec.get("suffix", ""),
                    "Placement": "toolbar"})
    return out


def render(inst: dict) -> str:
    station = inst.get("STATION", "")
    specs = json.loads(BOOKMARKS.read_text())
    for spec in specs:
        spec["instance"] = inst
    # Names and shapes per https://mozilla.github.io/policy-templates/ - Firefox
    # silently drops a policy whose shape is wrong.
    policies = {
        "Bookmarks": build_bookmarks(specs, station),
        # On a new profile Firefox's own defaults overwrite the first of ours.
        "NoDefaultBookmarks": True,
        "DisplayBookmarksToolbar": "always",
        "OverrideFirstRunPage": "",
        "OverridePostUpdatePage": "",
        "DontCheckDefaultBrowser": True,
    }
    home = inst.get("HANDOUT_URL") or inst.get("GATEWAY_URL", "")
    if home:
        policies["Homepage"] = {"URL": home, "StartPage": "homepage"}
    return json.dumps({"policies": policies}, ensure_ascii=False, indent=2) + "\n"


def main() -> int:
    inst = lab.instance()
    if not any(inst.get(f) for f in URL_FIELDS):
        print("bookmarks: OK no instance URLs on this VM; policy left alone")
        return 0
    try:
        rendered = render(inst)
    except Exception as exc:  # a bad render must not break the sync
        print(f"bookmarks: OK render failed ({exc}); existing policy kept")
        return 0
    changed = lab.write_if_different(DEST, rendered)
    count = len(json.loads(rendered)["policies"]["Bookmarks"])
    state = "CHANGED" if changed else "OK"
    print(f"bookmarks: {state} {count} bookmark(s) rendered from rev "
          f"{lab.rev()} -> {DEST}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
