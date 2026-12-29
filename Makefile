# Change flow: commit -> make push (GitHub main) -> restart lab-sync on each machine.
.PHONY: push check

check:
	python3 -m py_compile python/*.py python/tasks/*.py tools/*.py forwarder/*.py
	python3 -m unittest discover -s tests
	shellcheck sync/sync.sh bootstrap.sh
	ansible-playbook --syntax-check -i ansible/inventory.ini ansible/site.yml ansible/lab.yml ansible/lab-tasks/*.yml ansible/lab-check.yml ansible/update-desktops.yml

push:
	git push origin main
