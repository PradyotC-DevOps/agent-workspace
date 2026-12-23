# Hardened Dev Container Template for AI Coding Agents on Apple Silicon

Self-contained, isolated development workspace template for running AI coding agents safely inside a Colima (`vz` lightweight VM) + Docker Dev Container on Apple Silicon (M1 Pro).

## Architecture & Isolation Flow

```mermaid
flowchart TB
    subgraph Host["macOS Host (Apple Silicon)"]
        IDE["Antigravity IDE (Dev Container Client)"]
        Compose["Docker Compose (compose.yaml)"]
        DockerCLI["Docker CLI (same base binary)"]
        Repo["agent-workspace/ (host project folder)"]
        Blocked["$HOME, ~/.ssh, Keychain (not mounted)"]
    end

    subgraph Used["USED HERE: Colima vz Lightweight VM Path"]
        ColimaSock["~/.colima/default/docker.sock"]
        VM["Colima lightweight VM: Apple vz (4 CPU / 6 GB cap, no GUI bloat)"]
        MountGate["virtiofs share (make init passes --mount $PWD:w)"]
        Engine["Docker Engine inside vz VM"]
        WS["workspace (non-root vscode, cap_drop ALL, no-new-privileges, 4 CPU / 4 GB, :ro host configs)"]
        OFF["sandbox-offline (network_mode: none, cap_drop ALL, 2 CPU / 2 GB, :ro repo, no pip_cache)"]
        DB[("agent_memory volume (native Linux FS, safe SQLite WAL)")]
        DBOFF[("agent_memory_offline volume (isolated offline DB)")]
        PIP[("pip_cache volume (workspace only, never shared offline)")]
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
    MountGate -->|"2. VM -> container (.:/workspace + :ro overlays)"| WS
    Blocked -.->|"blocked by VM --mount & container bind-mount"| WS

    WS --> DB
    WS --> PIP
    OFF --> DBOFF

    DockerCLI -.->|"ignored"| DefaultSock
    DefaultSock --> VendorVM
```

**Why a lightweight VM (`vz`) instead of a heavier stock VM:**
- **Smaller attack & resource surface**: Colima boots a minimal Linux VM via Apple's native `Virtualization.framework` (`vz`) with an explicit `4 CPU / 6 GB RAM` cap and zero bundled GUI/background daemons (note: this is a lightweight VM, not a Firecracker-style microVM).
- **Explicit socket pinning**: The same `Docker CLI` used by both Antigravity IDE and Docker Compose routes to `~/.colima/default/docker.sock` (`colima` context) instead of `/var/run/docker.sock`.
- **Open-source & auditable**: No hidden vendor defaults or broader automatic file-sharing rules.

**Why and how files are mounted:**
- **VM layer (`make init` passes `--mount "$PWD:w"`)**: Restricts Colima's `virtiofs` share to this project directory only instead of Colima's default `mounts: []` (which exposes `$HOME` as writable inside the VM). If you already have an existing Colima VM created with default mounts, recreate it or set explicit `mounts:` in `~/.colima/default/colima.yaml`.
- **Host-execution protections (`:ro` overlays)**: In `workspace`, `Makefile`, `compose.yaml`, `.devcontainer/`, `.vscode/`, `.git/hooks/`, and `.git/config` are mounted read-only so an agent cannot plant a Git hook or alter Compose/Make configs that execute on macOS later.
- **Offline mode (`sandbox-offline`)**: Mounts `.:/workspace:ro` with explicit writable mounts only on `artifacts/` and `html/`, uses a separate `agent_memory_offline` volume, and does **not** mount `pip_cache` (preventing cache poisoning between untrusted offline runs and the networked container).
- **SQLite & caches (native Linux named volumes)**: `agent_memory`, `agent_memory_offline`, and `pip_cache` live *inside* the VM's Linux disk to avoid `virtiofs` SQLite WAL locking/corruption issues.

### Threat Model

| Protects against | Does NOT protect against |
| --- | --- |
| Direct container reads/writes of `$HOME`, `~/.ssh`, Keychains, and `/var/run/docker.sock` | Linux kernel or `vz` hypervisor escape vulnerabilities |
| Privilege escalation inside the container (`vscode` UID 1000, `cap_drop: ALL`, `no-new-privileges`, `core=0`) | Data exfiltration over allowed outbound network in `workspace` (no egress proxy/allowlist by default) |
| Silent host execution via tampered `.git/hooks/`, `.git/config`, `Makefile`, `compose.yaml`, `.devcontainer/`, or `.vscode/` | Malicious edits to regular source files/scripts that you later run on the host without reviewing |
| `pip_cache` poisoning or live DB corruption from `sandbox-offline` | Prompt injection acting within the permissions of an API token you intentionally pass via `-e` |
| Runaway container CPU/RAM usage (`4 CPU / 4 GB` in `workspace`, `2 CPU / 2 GB` in `sandbox-offline`) | Full multi-tenant / hostile malware sandboxing (use dedicated throwaway VMs for that) |

### VM vs Shared-Kernel Container vs Lightweight VM (Security Boundaries)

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

    subgraph C3["3. Lightweight VM + Container (USED HERE: Colima vz)"]
        direction TB
        C3_App["Agent / Code (non-root vscode, cap_drop ALL, no-new-privileges, core=0)"]
        C3_CBound["- - - - BOUNDARY 2: Container namespaces / :ro mounts / cap_drop - - - -"]
        C3_Eng["Docker Engine (inside lightweight VM)"]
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
| **Lightweight VM (`Colima + vz`)** | **Separate minimal Linux kernel** + container boundary inside | Low / fast (`virtiofs`) | Gives **two stacked boundaries** (VM + container) with a lean `4 CPU / 6 GB` footprint |

## Layout

- `compose.yaml` / `Dockerfile` / `.dockerignore` / `requirements.txt` — Hardened Linux container workspace (runs inside Colima `vz` VM) with `:ro` host-config overlays and isolated named volumes.
- `Makefile` — Shortcuts for setup (`--mount "$PWD:w"`), shell, testing, offline sandbox, backups, and shutdown.
- `.env.example` — Non-secret configuration defaults (prefer short-lived tokens over static secrets).
- `devbox.json` — Optional reproducible Nix environment via Devbox.
- `.devcontainer/` — Dev Container config attaching Antigravity IDE inside the container.
- `.vscode/` — Workspace editor settings and recommended extensions.
- `.github/workflows/ci.yml` — Automated Compose validation, syntax check, unit tests, and **live container isolation tests** in both `workspace` and `sandbox-offline`.
- `.agents/skills/` — Antigravity-discovered skills (see [workspace-ops](.agents/skills/workspace-ops/SKILL.md)).
- `memory/` — Standalone `sqlite-vec` checkpoint/token-log schema (`EMBED_DIM = 8` placeholder; not wired to an agent runtime yet).
- `tests/` — Unit tests (`test_checkpoint_store.py`) and container isolation smoke tests (`test_container_isolation.py`).
- `artifacts/` — Generated reports, exports, and saved outputs.
- `html/` — Standalone HTML pages, dashboards, and previews (including the static snapshot [isolation_explorer.html](html/isolation_explorer.html), which loads Tailwind from gstatic CDN).

## Quick Start

```bash
# One-command setup: starts Colima scoped to $PWD, builds container, fixes volume permissions, runs smoke test
make init
```

Common shortcuts (see `Makefile`):

```bash
make up              # Rebuild and start the workspace container
make shell           # Open a bash shell inside the container (as non-root vscode)
make demo            # Smoke-test sqlite-vec checkpoint memory
make test            # Syntax check + unit tests inside workspace
make test-isolation  # Verify container & offline isolation boundaries
make list            # List all runs, checkpoints, and memory docs
make latest          # Show the latest checkpoint
make backup-db       # WAL-safe online backup to artifacts/agent_memory_backup.db
make stop            # Stop the container and Colima cleanly
```

## Offline / Hardened Mode

For untrusted code or adversarial agent loops, use the optional `sandbox-offline` profile (`network_mode: none`, `cap_drop: [ALL]`, `cpus: 2`, `mem_limit: 2g`, `.:/workspace:ro`, writable `artifacts/` & `html/` only, separate `agent_memory_offline` volume, no `pip_cache`):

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

# 2. Stop the Colima VM (frees RAM & CPU on macOS)
colima stop
```

> Avoid `docker compose down -v` — the `-v` flag deletes the `agent_memory`, `agent_memory_offline`, and `pip_cache` volumes.
