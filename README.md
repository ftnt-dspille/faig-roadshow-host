# faig-roadshow-host

Boot-synced host configuration for the FortiAIGate roadshow pod. Every Linux
guest that runs `lab-sync` pulls this repo on every boot and applies it —
so a configuration change is a git commit, never a snapshot rebuild.

## How the pieces fit

```
Mac / any dev box                svc-onboard (pod LXC)          class guests (ws-*)
------------------               ----------------------         ---------------------
git push  ---->  git.lab         bare mirror of this repo       git pull (boot or
(git.lab =       (canonical)     git daemon :9418 (read for     systemctl start
source of truth)                 guests, write via the          lab-sync) -> apply
                 git push ---->  exposed pod port)              (ansible if
                 (mirror)                                       installed, else
                                                                python3 apply.py)
```

- **git.lab** (`dspille/faig-roadshow-host`) is the canonical repo.
- **svc-onboard** runs a read-mostly git mirror; pod guests have no route to
  git.lab or svc-01, but guest-to-guest works on the OOB net, so the guests
  pull from the mirror.
- **`lab-sync.service`** on each guest: clone-or-pull `/opt/lab-host`, then
  apply. Enabled at boot; `systemctl start lab-sync` applies without reboot.
- `apply` prefers `ansible-playbook` (if installed) and falls back to
  `python3 python/apply.py`, which runs every script in `python/tasks/` in
  name order. All tasks must be idempotent and offline-safe.

## First install on a fresh guest (one short command, run as root)

```sh
git clone git://<svc-onboard-ip>/faig-roadshow-host /opt/lab-host \
  && bash /opt/lab-host/bootstrap.sh
```

`bootstrap.sh` installs the systemd unit (and optionally ansible), syncs
`MIRROR_URL` into `/etc/lab-sync.env`, and runs the first apply. After that
the unit survives reboots; bake the installed state into a snapshot once and
all later changes ride the repo.

## Making a change

1. Commit and push to git.lab (`make push`).
2. Push the mirror (`make push-mirror MIRROR=git://<pod-ip>:<port>/faig-roadshow-host`).
3. On the guest: `systemctl restart lab-sync` (or just reboot).

`MIRROR_URL` on the guest points at the mirror; `make push-mirror` keeps the
mirror current. If the mirror is unreachable at boot, sync logs it and exits 0
— the guest boots on the last-applied state.

## Per-VM data: the two env files

The repo is public and pod-agnostic; everything per-VM lives in two files on
the guest, both written once by pod provisioning (see `ROLLOUT.md` for the
exact steps):

**`/etc/lab-host/instance.env`** — root 0644, **no secrets**, the non-secret
twin of secrets.env:

```sh
STATION=goodguy            # goodguy | badguy
STUDENT_ID=student03
GATEWAY_URL=https://<gateway-host>       # FortiAIGate console + data plane
FGT_URL=https://<pod-host>:13002         # the pod's device UIs
FMG_URL=https://<pod-host>:13044
FAZ_URL=https://<pod-host>:13048
HANDOUT_URL=https://<guide-host>/...     # the class handout page
# optional:
FAIG_CLASS_MODEL=<model-id>              # pin the class model (else first discovered)
```

**`/etc/lab-host/secrets.env`** — root 0600, secrets only, unchanged contract:
`STATION_KEY_SECRET` (this station's virtual key, matching `STATION`),
`GATEWAY_KEY_ID` (the key's display name, e.g. `goodguy-student03` —
convenient, not secret). The BYOD key is deliberately **not** here: it never
exists on the pod — students create it themselves in ch0/ch1 and the handout
owns that flow.

Both files are loaded by `sync.sh` into the apply environment. Missing fields
make a task skip **cleanly** — never crash the sync — and the motd says
"station not provisioned" loudly: a visibly broken desktop beats a silently
wrong one. When fortidemo gives pods stable DNS names, only the values change;
nothing in the repo does — that is the point of the indirection.

## The desktop experience (what the tasks build)

Baked once in the snapshot: Debian + XFCE + KasmVNC, Firefox, the FortiAgent
app binaries, lab-sync itself. Everything behavioral rides this repo:

| Task family (`python/tasks/`) | What it does |
|---|---|
| `bookmarks.py` | renders `/etc/firefox/policies/policies.json` from `templates/firefox-policies.json`: bookmarks bar = gateway console, FGT/FMG/FAZ, handout; titles carry the station; first-run page killed |
| `desktop_terminal.py` | `Ctrl+Alt+T` keybind (xfconf XML), `lab-terminal` launcher (Desktop + applications), generated `/etc/lab-host/station-env.sh` (identity + window title), `.bashrc` source line |
| `desktop_look.py` | renders `templates/wallpaper.svg` per station (goodguy teal/green, badguy red/amber, neutral = not provisioned) and points every backdrop at it — the badguy seat is data, never a second image |
| `faig_forwarder.py` | installs + enables `faig-forwarder.service`: `127.0.0.1:19090` → `GATEWAY_URL` (plain HTTP on loopback; the engine's TLS quirks, constraint F-C) |
| `fortiagent_station.py` | injects the provider `faig-roadshow-station` + the station key through the FortiAgent engine API (consent version read live, never hardcoded); skips cleanly until the engine exists on the image |
| `motd.py` | identity motd: station · student, scenario line, gateway, key name + presence, bookmarks/forwarder status, sync rev — the grading artifact |
| `story_badguy.py` | badguy story material as inert data: `shadow-ai-traffic.py` stub + `badguy-story.json` capstone seeds; activation rides the capstone chapter |

## Platform lesson (why the snapshot dance)

`snapshot_vm ... link=true` leaves the VM in "Require 'Install'" state: later
`synchronize`/forward rebuilds fail rc=254, and a diff-snapshot COW layer from
an interrupted export can silently zero recently-written small files at every
power action. The cure after any snapshot+link: `vm_lifecycle reinstall` once
(boots a clean disk from the new firmware) and then re-verify.
