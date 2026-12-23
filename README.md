# Agent Workspace

Self-contained, isolated development workspace for Antigravity IDE projects on Apple Silicon (M1 Pro).

## Architecture & Isolation Flow

```mermaid
flowchart TB
    subgraph Host["macOS Host (Apple Silicon)"]
        IDE["Antigravity IDE (Dev Container Client)"]
        Compose["Docker Compose (compose.yaml)"]
        DockerCLI["Docker CLI (same base binary)"]
        Repo["agent-workspace/ (host project folder)"]
        Blocked["$HOME, ~/.ssh, Keychain (never shared)"]
    end

    subgraph Used["USED HERE: Colima vz microVM Path"]
        ColimaSock["~/.colima/default/docker.sock"]
        VM["Colima microVM: Apple vz (4 CPU / 6 GB cap, fast boot, no GUI bloat)"]
        MountGate["virtiofs share (scoped strictly to agent-workspace/)"]
        Engine["Docker Engine inside vz microVM"]
        WS["workspace (non-root vscode, no-new-privileges, core=0)"]
        OFF["sandbox-offline (network_mode: none, cap_drop ALL, 2 CPU / 2 GB)"]
        DB[("agent_memory volume (native Linux FS, safe SQLite WAL)")]
        PIP[("pip_cache volume (native Linux FS, fast cache I/O)")]
    end

    subgraph NotUsed["NOT USED: Default / Docker Desktop VM Path"]
        DefaultSock["/var/run/docker.sock"]
        VendorVM["Full Stock VM (heavier footprint, bundled GUI/services, broader defaults)"]
    end

    IDE --> DockerCLI
    Compose --> DockerCLI

    DockerCLI -->|"active colima context"| ColimaSock
    ColimaSock --> VM --> Engine
    Engine --> WS
    Engine -.->|"make sandbox-offline"| OFF

    Repo -->|"1. host -> VM (virtiofs)"| MountGate
    MountGate -->|"2. VM -> container (.:/workspace:cached)"| WS
    Blocked -.->|"blocked (not shared)"| MountGate

    WS --> DB
    WS --> PIP

    DockerCLI -.->|"ignored"| DefaultSock
    DefaultSock --> VendorVM
```

**Why microVM (`vz`) instead of a heavier stock VM:**
- **Smaller attack & resource surface**: Colima boots a minimal Linux microVM via Apple's native `Virtualization.framework` (`vz`) with an explicit `4 CPU / 6 GB RAM` cap and zero bundled GUI/background daemons.
- **Explicit socket pinning**: The same `Docker CLI` used by both Antigravity IDE and Docker Compose routes to `~/.colima/default/docker.sock` (`colima` context) instead of `/var/run/docker.sock`.
- **Open-source & auditable**: No hidden vendor defaults or broader automatic file-sharing rules.

**Why and how files are mounted:**
- **Source code (`virtiofs` -> `.:/workspace:cached`)**: Only `agent-workspace/` crosses from macOS into the microVM via `virtiofs`, then bind-mounts to `/workspace`. Edits sync live and stay Git-reversible, while `$HOME`, `~/.ssh`, and Keychain never leave macOS.
- **SQLite & caches (native Linux named volumes)**: `agent_memory` (`/data/memory/agent_memory.db`) and `pip_cache` (`/home/vscode/.cache/pip`) live *inside* the VM's own Linux disk, avoiding `virtiofs` SQLite WAL locking/corruption issues and keeping I/O fast across container rebuilds.

## Layout

- `compose.yaml` / `Dockerfile` / `requirements.txt` — Isolated Linux container workspace (runs inside Colima `vz` VM) with named volumes for `sqlite-vec` and caches.
- `Makefile` — Shortcuts for setup, shell, testing, offline sandbox, backups, and shutdown.
- `.env.example` — Non-secret configuration defaults (prefer short-lived tokens over static secrets).
- `devbox.json` — Optional reproducible Nix environment via Devbox.
- `.devcontainer/` — Dev Container config attaching Antigravity IDE inside the container.
- `.vscode/` — Workspace editor settings and recommended extensions.
- `.github/workflows/ci.yml` — Automated Compose validation, syntax check, and unit tests.
- `.agents/skills/` — Antigravity-discovered skills (see [workspace-ops](.agents/skills/workspace-ops/SKILL.md)).
- `memory/` — `sqlite-vec` schema and Python helper for prompt-chain checkpoints, token usage logs, LLM summaries, and RAG embeddings.
- `tests/` — Unit tests for `memory/checkpoint_store.py`.
- `artifacts/` — Generated reports, exports, and saved outputs.
- `html/` — Standalone HTML pages, dashboards, and previews.

## Quick Start

```bash
# One-command setup: starts Colima, builds container, fixes volume permissions, runs smoke test
make init
```

Common shortcuts (see `Makefile`):

```bash
make up          # Rebuild and start the workspace container
make shell       # Open a bash shell inside the container (as non-root vscode)
make demo        # Smoke-test sqlite-vec checkpoint memory
make list        # List all runs, checkpoints, and memory docs
make latest      # Show the latest checkpoint
make backup-db   # WAL-safe online backup to artifacts/agent_memory_backup.db
make stop        # Stop the container and Colima cleanly
```

## Offline / Hardened Mode

For untrusted code or adversarial agent loops, use the optional `sandbox-offline` profile (`network_mode: none`, `cap_drop: [ALL]`, `cpus: 2`, `mem_limit: 2g`):

```bash
make sandbox-offline
```

## Secretless Temp Tokens (No Static `.env` Secrets)

Avoid storing long-lived API keys in `.env` files. Instead, inject **short-lived tokens** for a single command from the host:

- **OIDC / CLI-minted tokens** (e.g., `gcloud auth print-access-token`, `gh auth token`, AWS SSO):
  ```bash
  docker compose exec -e MY_API_TOKEN="<short-lived-token>" workspace python3 your_script.py
  ```
- **Passkey / Touch ID secret managers** (e.g., 1Password CLI `op run` or macOS Keychain): unlock on the host and inject into that single process so secrets never hit disk inside the container or repo.

## Shutting Down

```bash
# 1. Stop the workspace container cleanly (preserves named volumes)
docker compose stop

# 2. Stop the Colima microVM (frees RAM & CPU on macOS)
colima stop
```

> Avoid `docker compose down -v` — the `-v` flag deletes the `agent_memory` and `pip_cache` volumes.

## Isolation Rules

- Only this workspace directory is mounted into the container (never `$HOME`).
- The `sqlite-vec` database lives on a named Docker volume (`agent_memory`) so SQLite file locking is reliable and persists across container rebuilds.
- Use Git branches and diffs to review all agent-made changes before merging.
