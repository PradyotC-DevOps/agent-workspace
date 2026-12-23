.PHONY: up stop shell demo list latest test backup-db

BACKUP_FILE ?= /workspace/artifacts/agent_memory_backup.db

up:
	docker compose up -d --build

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
	docker compose exec workspace python3 -m py_compile memory/checkpoint_store.py

backup-db:
	docker compose exec workspace python3 -c "import sqlite3, os; src = sqlite3.connect(os.environ['AGENT_MEMORY_DB']); dst = sqlite3.connect('$(BACKUP_FILE)'); src.backup(dst); dst.close(); src.close(); print('Backed up DB to $(BACKUP_FILE)')"
