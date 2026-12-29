# faig-roadshow-host

Boot-synced host configuration for the FortiAIGate roadshow pod. Every Linux
guest that runs `lab-sync` pulls this repo on every boot and applies it —
so a configuration change is a git commit, never a snapshot rebuild.

## How the pieces fit

```
Any dev box                  GitHub (this repo, main)        Pod machines (svc-onboard, ws-*)
-----------                  ------------------------        --------------------------------
git push  ---------------->  source of truth  <------------  git pull at every boot
                                                             (lab-sync), then apply
```

- **GitHub** (`ftnt-dspille/faig-roadshow-host`, public) is the only source.
  Every machine pulls `main` from it over HTTPS. There is no mirror on the pod.
- The student desktops reach GitHub through the pod's FortiGate, so its policy
  must allow HTTPS to github.com.
- **`lab-sync.service`** on each machine: clone or pull `/opt/lab-host`, then
  apply. Enabled at boot; `systemctl restart lab-sync` applies without a reboot.
- `apply` prefers `ansible-playbook` (svc-onboard has it) and falls back to
  `python3 python/apply.py` (the desktops), which runs every script in
  `python/tasks/` in name order. All tasks must be idempotent and offline-safe.

## First install on a fresh machine (run as root)

```sh
git clone https://github.com/ftnt-dspille/faig-roadshow-host.git /opt/lab-host \
  && bash /opt/lab-host/bootstrap.sh
```

`bootstrap.sh` installs the systemd unit (and ansible if it can), writes the
clone's address to `MIRROR_URL` in `/etc/lab-sync.env`, and runs the first
apply. After that the unit survives reboots; bake the installed state into a
snapshot once and all later changes ride the repo.

## Making a change

1. `make check`, commit, and push `main` to GitHub (`make push`).
2. On each machine: `systemctl restart lab-sync` (or reboot).
3. Read the result in `/var/log/lab-sync.log`. On a desktop the apply ends with
   `N of N task(s) applied`; a failed task is named there.

If GitHub is unreachable at boot, sync logs it and exits 0: the machine starts
on the last-applied state.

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
GUIDE_URL=https://<guide-host>/doc       # the guide, for the Lab Notes page
# optional:
FAIG_CLASS_MODEL=<model-id>              # pin the class model (else first discovered)
GATEWAY_TLS_VERIFY=no                    # only for a gateway without a trusted certificate
```

**`/etc/lab-host/secrets.env`** — root 0600, secrets only, unchanged contract:
`STATION_KEY_SECRET` (this station's virtual key, matching `STATION`),
`GATEWAY_KEY_ID` (the key's display name, e.g. `goodguy-student03` —
convenient, not secret). The BYOD key is deliberately **not** here: it never
exists on the pod — students create it themselves in ch0/ch1 and the handout
owns that flow.

Leave out the line of any device a pod doesn't have; nothing that needs it is set up.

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
| `bookmarks.py` | renders `/etc/firefox/policies/policies.json` from `templates/firefox-bookmarks.json`: bookmarks bar = this lab's FortiAIGate, plus on badguy the public AI sites that Sam opens; first-run page killed. A lab whose student is still `student00` was not handed out yet, so the gateway saved in its image is not used |
| `desktop_terminal.py` | `Ctrl+Alt+T` keybind (xfconf XML), `lab-terminal` launcher (Desktop + applications), default apps for the dock's icons, generated `/etc/lab-host/station-env.sh` (identity + window title), `.bashrc` source line |
| `desktop_look.py` | renders `templates/wallpaper.svg` per station (goodguy teal/green, badguy red/amber, neutral = not provisioned) and points every backdrop at it (installs `librsvg2-common` once, or XFCE can't draw it) — the badguy seat is data, never a second image |
| `desktop_notes.py` | **Lab Notes** icon: opens the guide's commands for this station, with Copy buttons. The page comes from the guide at `GUIDE_URL`; nothing of it is in this repo |
| `no_inside_reboot.py` | on the lab controller only: refuses `reboot`, which would leave the container without its network |
| `status_page.py` | on the lab controller only: the status page (`python/lab_status.py`, port 8080) and a health check every ten minutes |
| `desktop_session.py` | adds `XAUTHORITY` to the KasmVNC startup file, so Firefox (a snap) can open on the desktop |
| `dhcp_identity.py` | makes the AI Users port ask for an address by its network card; the desktops share one image and machine-id, and would otherwise both get the same address |
| `faig_forwarder.py` | installs + enables `faig-forwarder.service`: `127.0.0.1:19090` → `GATEWAY_URL` (plain HTTP on loopback, certificate checked on the way out; the engine's TLS quirks, constraint F-C) |
| `fortiagent_station.py` | injects the provider `faig-roadshow-station` + the station key through the FortiAgent engine API (consent version read live, never hardcoded); skips cleanly until the engine exists on the image |
| `motd.py` | identity motd: station · student, scenario line, gateway, key name + presence, bookmarks/forwarder status, sync rev — the grading artifact |
| `story_badguy.py` | badguy story material as inert data: `shadow-ai-traffic.py` stub + `badguy-story.json` capstone seeds; activation rides the capstone chapter |

## Platform lesson (why the snapshot dance)

`snapshot_vm ... link=true` leaves the VM in "Require 'Install'" state: later
`synchronize`/forward rebuilds fail rc=254, and a diff-snapshot COW layer from
an interrupted export can silently zero recently-written small files at every
power action. The cure after any snapshot+link: `vm_lifecycle reinstall` once
(boots a clean disk from the new firmware) and then re-verify.

## Changing labs that are already running

Every machine follows the `class` branch: it looks for a new version at boot and every ten minutes, and applies it
without a restart. `main` is where work is prepared; nothing reaches a class until it's on `class`.

1. Change what a desktop has with a task in `python/tasks/`, or change the lab's devices with a playbook in
   `ansible/lab-tasks/` (rules in `ansible/lab.yml`). Tasks have to be safe to repeat.
2. `make check`, merge to `main`, try it on one lab (`BRANCH=main` in `/etc/lab-sync.env`, then `lab-sync`).
3. Release it: `git push origin main:class`.

To have it at once, use **Get lab updates** on the lab's status page. `/var/lib/lab-host/sync.json` on each machine
says which version it has and whether it worked; the status page shows it for all of them. If git can't be reached or
a task fails, the lab keeps running as it was, and the machine tries again ten minutes later.

## The lab's version

`LAB_VERSION` is the version of the lab image that new labs should come from. It is also shown in Fabric Studio's
Version column, and a copy keeps it. Raise it only when a new image is made, not for each release. `status.json` on a
lab's status page has both: `lab_version`, the image the lab came from, and `latest_lab_version`, this file. When they
differ, or `lab_version` is empty, the lab came from an older image.

## The FortiAIGate connector on a new lab

Students point it at their own gateway. Until then it is on with the address `not-set.invalid`, which leads nowhere: this
FortiOS build starts the connector's process only when the FortiGate boots with the connector on, so a connector that is off
doesn't work after a restart, whatever the student types. A lab saved with a real gateway gets that address taken out once,
during the lab controller's first setup (`ansible/lab-tasks/10-connector-ready-at-first-setup.yml`). To give a lab back
its starting state by hand, set the server to `not-set.invalid` and leave the status on.

## Restarting a machine

- **The lab controller (`svc-onboard`):** power it off and on in Fabric Studio, or with
  `fabric_studio.admin.power_cycle(client, vm_id)`. Never reboot it from inside: Fabric Studio doesn't connect the
  new network ports that the container gets, and its **Synchronize** doesn't repair that. If a lab's status page is
  dark while Fabric Studio says that the machine runs, this is the first thing to try.
- **The desktops:** either way works, also from the desktop's own menu.

## Using a lab for another class

On the lab controller, run `sudo python3 /opt/lab-host/python/lab_status.py reset`. It forgets which steps the student finished. A step that is still
set up in the lab counts again at the next check, so undo it first: the connector and the AI block on the FortiGate, and
the Python chapter's files on ws-badguy. A new copy of a lab starts with nothing done.
