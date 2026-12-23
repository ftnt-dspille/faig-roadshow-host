# Change flow: commit -> make push (git.lab) -> make push-mirror (pod) -> restart lab-sync on the guest.
CANONICAL := git@git.lab:dspille/faig-roadshow-host.git
# Mirror = the pod's exposed git-daemon port (set per pod; see README).
MIRROR ?=

.PHONY: push push-mirror check

check:
	python3 -m py_compile python/apply.py python/tasks/*.py tools/*.py forwarder/*.py
	shellcheck sync/sync.sh bootstrap.sh
	ansible-playbook --syntax-check -i ansible/inventory.ini ansible/site.yml

push:
	git push origin main

push-mirror:
ifndef MIRROR
	$(error MIRROR=git://<pod-ip>:<port>/faig-roadshow-host required)
endif
	git push $(MIRROR) main
