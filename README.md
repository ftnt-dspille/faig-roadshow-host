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

## Platform lesson (why the snapshot dance)

`snapshot_vm ... link=true` leaves the VM in "Require 'Install'" state: later
`synchronize`/forward rebuilds fail rc=254, and a diff-snapshot COW layer from
an interrupted export can silently zero recently-written small files at every
power action. The cure after any snapshot+link: `vm_lifecycle reinstall` once
(boots a clean disk from the new firmware) and then re-verify.
