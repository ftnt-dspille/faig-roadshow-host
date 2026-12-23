# ROLLOUT — the desktop experience, per VM

What lands when this branch merges and the next `lab-sync` runs. Written from
the design doc (`DESKTOP-AND-MCP-DESIGN.md` Part 1); nothing here contacts the
gateway or needs a pod login beyond the listed steps.

## The merge + sync order (same as every repo change)

1. Review this branch; merge to `main`.
2. `make push` (canonical git.lab), then `make push-mirror MIRROR=...` for each
   pod that should pick it up.
3. On each guest: `systemctl restart lab-sync` (or reboot).

**Status of this writing-up: the goodguy workstation rollout has NOT been
run.** The workshop pod is shared; rollout gets its own explicit step after
review. When it runs, do step 3 on the goodguy workstation and verify with
the checklist below.

## What happens on next sync, per VM family

**goodguy seat** (`instance.env` STATION=goodguy):
- motd becomes the identity block (station · student, scenario, gateway, key
  name + presence, bookmarks/forwarder status, sync rev).
- Firefox gets a managed bookmarks bar (gateway console, FGT/FMG/FAZ, handout)
  and loses its first-run page; titles carry the station.
- Wallpaper renders in the goodguy theme with the seat identity; every
  backdrop points at it.
- `Ctrl+Alt+T` opens a terminal whose window title is `goodguy · <student>`;
  a `lab-terminal` launcher lands on the Desktop and in the applications menu.
- `faig-forwarder.service` runs `127.0.0.1:19090 → GATEWAY_URL` (loopback).
- FortiAgent gets provider `faig-roadshow-station` pointing at the forwarder
  with the station key injected via the engine API — the seat starts governed.
- Story material present but inert.

**badguy seat** (STATION=badguy): everything above with red/amber identity,
the `shadow-AI station` scenario line (motd + wallpaper), the
`badguy-<student>` key from its own `secrets.env`, and the story files noted
in the motd. Still inert until the capstone chapter arms them.

**Unprovisioned VM** (no `instance.env`): every task skips cleanly; the motd
says `NOT PROVISIONED` with the fix written out; the wallpaper goes neutral
with the same message. Nothing crashes, nothing half-applies.

**BYOD-affected**: nothing changes on the pod. The BYOD key never exists here;
the student's own laptop flow (provider URL = real `GATEWAY_URL`, not the
forwarder; key `byod-<student>`) is the handout's job, per design §1.6.

## What an instructor does once per new pod (checklist §1.8, short form)

1. Create the two desktop VMs from the base snapshot.
2. Write `/etc/lab-host/instance.env` on each (values above; one-liner:

   ```sh
   sudo tee /etc/lab-host/instance.env >/dev/null <<'EOF'
   STATION=goodguy
   STUDENT_ID=student03
   GATEWAY_URL=https://<gateway-host>
   FGT_URL=https://<pod-host>:13002
   FMG_URL=https://<pod-host>:13044
   FAZ_URL=https://<pod-host>:13048
   HANDOUT_URL=https://<guide-host>/<handout-page>
   EOF
   sudo chmod 644 /etc/lab-host/instance.env
   ```

3. Write `/etc/lab-host/secrets.env` on each (`STATION_KEY_SECRET` for that
   station's pre-created key; `GATEWAY_KEY_ID=<station>-<student>`), root 600.
4. Bootstrap if the guest is not lab-synced yet (the README one-liner), then
   `systemctl restart lab-sync`.
5. Verify (~5 min): motd identity block; bookmarks bar loads all five surfaces;
   wallpaper matches the station; Ctrl+Alt+T opens a titled terminal;
   `systemctl status faig-forwarder` active; one benign FortiAgent turn lands
   in the gateway's Traffic Log under the station key.

## Known gaps / NEEDS-EXPLORE (tracked here, not hidden)

- **Firefox policies path on the snap build**: `/etc/firefox/policies/` is the
  standard path for distro builds and is honored by the Ubuntu snap; verify on
  first rollout (open Firefox, check `about:policies`).
- **FortiAgent engine paths on the KasmVNC image**: the engine API injection
  skips cleanly until `~<user>/.config/ftnt-ai-agent-harness/engine/runtime.json`
  exists; the app's first-run state on the image needs one explore pass. Also
  confirm the exact runtime.json field names (`host`/`port`/`token` proven on
  the svc-01 engine, v1.0.7) match the image's build.
- **Class model selection**: defaults to the first discovered model the
  station key may call; pin with `FAIG_CLASS_MODEL` in `instance.env` once the
  class model is chosen.
- **Keybind/backdrop edits are xfconf XML file edits**: they land at the next
  session start (lab-sync applies at boot, before login — the normal path). A
  mid-session timer run can be overwritten by a running xfconfd; relogin or
  reboot re-applies.
- **Whisker favorites deliberately skipped** (design §1.2: don't fight the
  panel); keybind + desktop icon carry the UX.
- **Forwarder runs as a system service (`User=nobody`), not the design doc's
  "systemd user service"**: lab-sync applies at boot without a user session
  and a user unit would need lingering; this matches the proven svc-01
  `faig-forwarder` pattern. Same behavior, one less dependency — to be
  blessed at review.
