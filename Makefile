.PHONY: init check-colima-mounts sync-in fetch-agent up stop shell sandbox-offline demo list latest test test-isolation backup-db

BACKUP_FILE ?= /workspace/artifacts/agent_memory_backup.db
COLIMA_CONFIG ?= $(HOME)/.colima/default/colima.yaml

check-colima-mounts:
	@if [ "$(ALLOW_DEFAULT_COLIMA_MOUNTS)" = "1" ]; then \
		echo "WARNING: Skipping Colima mount check (ALLOW_DEFAULT_COLIMA_MOUNTS=1)"; \
	elif [ -f "$(COLIMA_CONFIG)" ]; then \
		python3 -c 'import os, re, sys; cfg = open(os.path.expanduser("$(COLIMA_CONFIG)")).read(); m = re.search(r"^mounts:\s*(.*)", cfg, re.M); val = m.group(1).strip() if m else "[]"; home = os.path.expanduser("~"); bad = (val in ("[]", "null", "")) or (f"location: {home}" in cfg) or ("location: ~" in cfg and "location: ~/" not in cfg); sys.exit("ERROR: Existing Colima VM has broad/default $$HOME mounts in $(COLIMA_CONFIG).\nRecreate with: colima delete && make init\n(Or override with ALLOW_DEFAULT_COLIMA_MOUNTS=1)") if bad else print("Colima mount check OK")'; \
	fi

init: check-colima-mounts
	@if colima status >/dev/null 2>&1; then \
		echo "Colima is already running."; \
	else \
		colima start --vm-type vz --mount-type virtiofs --mount "$$PWD:w" --cpu 4 --memory 6 --disk 40; \
	fi
	docker compose up -d --build
	$(MAKE) sync-in
	docker compose exec workspace python3 memory/checkpoint_store.py --demo

sync-in:
	docker compose exec workspace bash -c 'if [ ! -d /workspace/.git ]; then git -c safe.directory=/host-repo -c safe.directory=/host-repo/.git clone /host-repo /workspace; else git -c safe.directory=/host-repo -c safe.directory=/host-repo/.git -C /workspace fetch origin && echo "Fetched latest host commits into origin/* inside /workspace"; fi'

fetch-agent:
	docker compose exec workspace bash -c 'git -C /workspace bundle create /tmp/agent-changes.bundle HEAD'
	docker compose exec -T workspace cat /tmp/agent-changes.bundle > /tmp/agent-changes.bundle
	docker compose exec workspace rm -f /tmp/agent-changes.bundle
	git bundle verify /tmp/agent-changes.bundle
	git fetch /tmp/agent-changes.bundle HEAD:refs/heads/agent/review --force
	rm -f /tmp/agent-changes.bundle
	@echo "Fetched agent commits into branch agent/review. Review before merging:"
	@echo "  git diff main...agent/review"
	git diff --stat main...agent/review

up:
	docker compose up -d --build

sandbox-offline:
	docker compose --profile offline run --rm sandbox-offline bash

stop:
	docker compose stop
	colima stop

shell:
	docker compose exec workspace bash

demo:
	docker compose exec workspace python3 memory/checkpoint_store.py --demo

list:
	docker compose exec workspace python3 memory/checkpoint_store.py --list

latest:
	docker compose exec workspace python3 memory/checkpoint_store.py --latest

test:
	docker compose exec workspace python3 -m py_compile memory/checkpoint_store.py tests/test_checkpoint_store.py tests/test_container_isolation.py
	docker compose exec workspace python3 -m unittest discover -s tests -v

test-isolation:
	docker compose exec -e REQUIRE_CONTAINER_ISOLATION=1 -e EXPECT_HOST_REPO_RO=1 workspace python3 -m unittest tests/test_container_isolation.py -v
	docker compose --profile offline run --rm -e REQUIRE_CONTAINER_ISOLATION=1 -e EXPECT_OFFLINE=1 sandbox-offline python3 -m unittest tests/test_container_isolation.py -v

backup-db:
	docker compose exec workspace python3 -c "import sqlite3, os; src = sqlite3.connect(os.environ['AGENT_MEMORY_DB']); dst = sqlite3.connect('$(BACKUP_FILE)'); src.backup(dst); dst.close(); src.close(); print('Backed up DB to $(BACKUP_FILE)')"
