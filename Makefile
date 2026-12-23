# Change flow: commit -> make push (git.lab) -> make push-mirror (pod) -> restart lab-sync on the guest.
CANONICAL := git@git.lab:dspille/faig-roadshow-host.git
# Mirror = the pod's exposed git-daemon port (set per pod; see README).
MIRROR ?=

.PHONY: push push-mirror

push:
	git push origin main

push-mirror:
ifndef MIRROR
	$(error MIRROR=git://<pod-ip>:<port>/faig-roadshow-host required)
endif
	git push $(MIRROR) main
