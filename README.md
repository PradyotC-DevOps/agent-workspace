# Agent Workspace

Self-contained, isolated development workspace for Antigravity IDE projects on Apple Silicon (M1 Pro).

## Architecture & Isolation Flow

```mermaid
flowchart TB
    subgraph Host["macOS Host (Apple Silicon)"]
        IDE["Antigravity IDE (Dev Container Client)"]
        Compose["Docker Compose (compose.yaml)"]
        DockerCLI["Docker CLI (same base binary)"]
        Repo["agent-workspace/ (ONLY mounted folder)"]
        Blocked["$HOME, ~/.ssh, Keychain (NEVER mounted)"]
    end

    subgraph Used["USED HERE: Colima vz Socket Path"]
        ColimaSock["~/.colima/default/docker.sock"]
        VM["Colima microVM (Apple vz + virtiofs | 4 CPU, 6 GB RAM)"]
        Engine["Docker Engine inside vz VM"]
        WS["workspace (non-root vscode, no-new-privileges, core=0)"]
        OFF["sandbox-offline (no network, cap_drop ALL, 2 CPU / 2 GB)"]
        DB[("agent_memory volume (sqlite-vec + WAL)")]
        PIP[("pip_cache volume (/home/vscode/.cache/pip)")]
    end

    subgraph NotUsed["NOT USED: Default / Docker Desktop Path"]
        DefaultSock["/var/run/docker.sock"]
        VendorVM["Stock Docker Desktop VM (broader defaults, extra services)"]
    end

    IDE --> DockerCLI
    Compose --> DockerCLI

    DockerCLI -->|"active colima context"| ColimaSock
    ColimaSock --> VM --> Engine
    Engine --> WS
    Engine -.->|"make sandbox-offline"| OFF
    Repo -->|"bind mount /workspace"| WS
    WS --> DB
    WS --> PIP

    DockerCLI -.->|"ignored"| DefaultSock
    DefaultSock --> VendorVM
```

**Why Colima `vz` socket changes the boundary:**
- **Socket pinning**: Antigravity attaches directly to `~/.colima/default/docker.sock` (`colima` context), never falling back to `/var/run/docker.sock`.
- **Tighter VM boundary**: Colima runs a minimal Linux microVM via Apple's `Virtualization.framework` (`vz`) with an explicit `4 CPU / 6 GB RAM` cap and fast `virtiofs` mount scoped strictly to `agent-workspace/`.
- **No hidden defaults**: Stock Docker Desktop brings extra background services and broader default file-sharing rules; bypassing it keeps the sandbox auditable, lightweight, and 100% open-source.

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
