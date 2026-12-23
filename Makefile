.PHONY: init up stop shell sandbox-offline demo list latest test test-isolation backup-db

BACKUP_FILE ?= /workspace/artifacts/agent_memory_backup.db

init:
	@if colima status >/dev/null 2>&1; then \
		echo "Colima is already running (verify mounts with: colima list)"; \
	else \
		colima start --vm-type vz --mount-type virtiofs --mount "$$PWD:w" --cpu 4 --memory 6 --disk 40; \
	fi
	docker compose up -d --build
	docker compose exec workspace python3 memory/checkpoint_store.py --demo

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
	docker compose exec -e REQUIRE_CONTAINER_ISOLATION=1 workspace python3 -m unittest tests/test_container_isolation.py -v
	docker compose --profile offline run --rm -e REQUIRE_CONTAINER_ISOLATION=1 -e EXPECT_OFFLINE=1 sandbox-offline python3 -m unittest tests/test_container_isolation.py -v

backup-db:
	docker compose exec workspace python3 -c "import sqlite3, os; src = sqlite3.connect(os.environ['AGENT_MEMORY_DB']); dst = sqlite3.connect('$(BACKUP_FILE)'); src.backup(dst); dst.close(); src.close(); print('Backed up DB to $(BACKUP_FILE)')"
