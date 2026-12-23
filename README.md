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
        MountGate["virtiofs share (Colima default mounts $HOME into VM)"]
        Engine["Docker Engine inside vz microVM"]
        WS["workspace (non-root vscode, no-new-privileges, core=0)"]
        OFF["sandbox-offline (network_mode: none, cap_drop ALL, 2 CPU / 2 GB)"]
        DB[("agent_memory volume (native Linux FS, safe SQLite WAL)")]
        DBOFF[("agent_memory_offline volume (isolated offline DB)")]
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
    Blocked -.->|"blocked by container bind-mount (not mounted in container)"| WS

    WS --> DB
    WS --> PIP
    OFF --> DBOFF
    OFF --> PIP

    DockerCLI -.->|"ignored"| DefaultSock
    DefaultSock --> VendorVM
```

**Why microVM (`vz`) instead of a heavier stock VM:**
- **Smaller attack & resource surface**: Colima boots a minimal Linux microVM via Apple's native `Virtualization.framework` (`vz`) with an explicit `4 CPU / 6 GB RAM` cap and zero bundled GUI/background daemons.
- **Explicit socket pinning**: The same `Docker CLI` used by both Antigravity IDE and Docker Compose routes to `~/.colima/default/docker.sock` (`colima` context) instead of `/var/run/docker.sock`.
- **Open-source & auditable**: No hidden vendor defaults or broader automatic file-sharing rules.

**Why and how files are mounted:**
- **Boundary accuracy (`virtiofs` vs. container bind-mount)**: With Colima's default `mounts: []` in `~/.colima/default/colima.yaml`, Colima mounts `$HOME` (writable) into the **microVM** itself. It is the **Docker Compose bind-mount** (`.:/workspace:cached`) that restricts the **container** strictly to `agent-workspace/`, keeping `$HOME`, `~/.ssh`, and Keychain unmounted inside the container. To tighten the VM boundary too, set explicit `mounts:` in `~/.colima/default/colima.yaml` pointing only at this repo.
- **SQLite & caches (native Linux named volumes)**: `agent_memory` (`/data/memory/agent_memory.db`), `agent_memory_offline` (for `sandbox-offline`), and `pip_cache` (`/home/vscode/.cache/pip`) live *inside* the VM's own Linux disk, avoiding `virtiofs` SQLite WAL locking/corruption issues and keeping untrusted offline runs from touching the live database.

### VM vs Shared-Kernel Container vs microVM (Security Boundaries)

```mermaid
flowchart TB
    subgraph C1["1. Shared-Kernel Container (Linux)"]
        direction TB
        C1_App["App + Container Userland (rootfs)"]
        C1_Bound["- - - - SECURITY BOUNDARY: Namespaces / cgroups only - - - -"]
        C1_RT["Container Runtime (runc / containerd)"]
        C1_Kern["Host Linux Kernel (SHARED across all containers)"]
        C1_HW["Hardware"]
        C1_App --- C1_Bound --- C1_RT --- C1_Kern --- C1_HW
    end

    subgraph C2["2. Traditional Full VM"]
        direction TB
        C2_App["App + Full Guest OS Userland (daemons, GUI/tools)"]
        C2_GKern["Dedicated Guest OS Kernel"]
        C2_VHW["Virtualization Layer (full emulated hardware + BIOS)"]
        C2_Bound["- - - - SECURITY BOUNDARY: Hypervisor (separate kernel) - - - -"]
        C2_Hyp["Hypervisor (QEMU / VMware / Desktop VM)"]
        C2_Host["Host OS"]
        C2_HW["Hardware"]
        C2_App --- C2_GKern --- C2_VHW --- C2_Bound --- C2_Hyp --- C2_Host --- C2_HW
    end

    subgraph C3["3. microVM + Container (USED HERE: Colima vz)"]
        direction TB
        C3_App["Agent / Code (non-root vscode, no-new-privileges, core=0)"]
        C3_CBound["- - - - BOUNDARY 2: Container namespaces / cap_drop - - - -"]
        C3_Eng["Docker Engine (inside microVM)"]
        C3_GKern["Dedicated Minimal Linux Kernel (no GUI bloat)"]
        C3_VBound["- - - - BOUNDARY 1: Apple vz Hypervisor (separate kernel) - - - -"]
        C3_VZ["Virtualization Layer: Apple Virtualization.framework (vz)"]
        C3_Host["Host OS: macOS (Apple Silicon)"]
        C3_HW["Hardware (M1 Pro)"]
        C3_App --- C3_CBound --- C3_Eng --- C3_GKern --- C3_VBound --- C3_VZ --- C3_Host --- C3_HW
    end

    style C1_Bound fill:none,stroke:#d97706,stroke-width:2px,stroke-dasharray:6 4
    style C2_Bound fill:none,stroke:#dc2626,stroke-width:2px,stroke-dasharray:6 4
    style C3_CBound fill:none,stroke:#d97706,stroke-width:2px,stroke-dasharray:6 4
    style C3_VBound fill:none,stroke:#16a34a,stroke-width:2px,stroke-dasharray:6 4
```

| Model | Kernel Isolation | Overhead / Boot | Why / Why Not Here |
| --- | --- | --- | --- |
| **Shared-kernel container** | Shared host kernel (namespaces/cgroups only) | Lowest / instant | macOS has no native Linux kernel, and a kernel bug can affect the host |
| **Traditional full VM** | Separate guest kernel + emulated devices | Highest / slower | Stronger isolation, but heavier RAM/CPU and extra background services |
| **microVM (`Colima + vz`)** | **Separate minimal Linux kernel** + container boundary inside | Low / fast (`virtiofs`) | Gives **two stacked boundaries** (VM + container) with a lean `4 CPU / 6 GB` footprint |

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
- `tests/` — Unit tests for `memory/checkpoint_store.py` and container isolation smoke tests (`tests/test_container_isolation.py`).
- `artifacts/` — Generated reports, exports, and saved outputs.
- `html/` — Standalone HTML pages, dashboards, and previews (including the interactive [isolation_explorer.html](html/isolation_explorer.html)).

## Quick Start

```bash
# One-command setup: starts Colima, builds container, fixes volume permissions, runs smoke test
make init
```

Common shortcuts (see `Makefile`):

```bash
make up          # Rebuild and start the workspace container
make shell       # Open a bash shell inside the container (as non-root vscode)
make demo            # Smoke-test sqlite-vec checkpoint memory
make test            # Syntax check + unit tests inside workspace
make test-isolation  # Verify container & offline isolation boundaries
make list            # List all runs, checkpoints, and memory docs
make latest      # Show the latest checkpoint
make backup-db   # WAL-safe online backup to artifacts/agent_memory_backup.db
make stop        # Stop the container and Colima cleanly
```

## Offline / Hardened Mode

For untrusted code or adversarial agent loops, use the optional `sandbox-offline` profile (`network_mode: none`, `cap_drop: [ALL]`, `cpus: 2`, `mem_limit: 2g`, separate `agent_memory_offline` volume):

```bash
make sandbox-offline
```

> Note: `/workspace` remains writable inside `sandbox-offline` so offline scripts can write outputs to `artifacts/` and `html/`. Change `.:/workspace:cached` to `.:/workspace:ro` in `compose.yaml` if running untrusted code that must not modify the repo.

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

- Only this workspace directory is bind-mounted into the container (never `$HOME`). Note that Colima's default `mounts: []` still exposes `$HOME` to the VM layer unless explicitly restricted in `~/.colima/default/colima.yaml`.
- The `sqlite-vec` database lives on a named Docker volume (`agent_memory`; `sandbox-offline` uses a separate `agent_memory_offline` volume) so SQLite file locking is reliable and persists across container rebuilds.
- Run `make test-isolation` to verify both `workspace` and `sandbox-offline` security boundaries programmatically.
- Use Git branches and diffs to review all agent-made changes before merging.
