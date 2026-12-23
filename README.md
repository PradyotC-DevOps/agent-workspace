# Agent Workspace

Self-contained, isolated development workspace for Antigravity IDE projects on Apple Silicon (M1 Pro).

## Layout

- `compose.yaml` / `Dockerfile` — Isolated Linux container workspace (runs inside Colima `vz` VM) with named volumes for `sqlite-vec` and caches.
- `devbox.json` — Optional reproducible Nix environment via Devbox.
- `.devcontainer/` — Dev Container config attaching Antigravity IDE inside the container.
- `.vscode/` — Workspace editor settings and recommended extensions.
- `.agents/skills/` — Antigravity-discovered skills (see [workspace-ops](.agents/skills/workspace-ops/SKILL.md)).
- `memory/` — `sqlite-vec` schema and Python helper for prompt-chain checkpoints, token usage logs, LLM summaries, and RAG embeddings.
- `artifacts/` — Generated reports, exports, and saved outputs.
- `html/` — Standalone HTML pages, dashboards, and previews.

## Quick Start

```bash
# 1. Start Colima (Apple Virtualization.framework)
colima start --vm-type vz --mount-type virtiofs --cpu 4 --memory 6 --disk 40

# 2. Build and start the isolated workspace container
docker compose up -d --build

# 3. Smoke-test the sqlite-vec checkpoint memory layer
docker compose exec workspace python3 memory/checkpoint_store.py --demo

# 4. Open a shell inside the isolated workspace
docker compose exec workspace bash
```

## Shutting Down

```bash
# 1. Stop the workspace container cleanly (preserves named volumes)
docker compose stop

# 2. Stop the Colima microVM (frees RAM & CPU on macOS)
colima stop
```

> Avoid `docker compose down -v` — the `-v` flag deletes the `agent_memory` and `workspace_venv` volumes.

## Isolation Rules

- Only this workspace directory is mounted into the container (never `$HOME`).
- The `sqlite-vec` database lives on a named Docker volume (`agent_memory`) so SQLite file locking is reliable and persists across container rebuilds.
- Use Git branches and diffs to review all agent-made changes before merging.
