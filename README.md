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
        MountGate["virtiofs share (make init passes --mount $PWD:w & fails loudly on $HOME)"]
        Engine["Docker Engine inside vz VM"]
        WS["workspace (non-root vscode, cap_drop ALL, no-new-privileges, 4 CPU / 4 GB)"]
        WORK[("agent_work volume (/workspace, isolated Linux git clone)")]
        OFF["sandbox-offline (network_mode: none, cap_drop ALL, 2 CPU / 2 GB, :ro repo)"]
        DB[("agent_memory volume (native Linux FS, safe SQLite WAL)")]
        DBOFF[("agent_memory_offline volume (isolated offline DB)")]
        OFFOUT[("agent_offline_out volume (/out, no writable host mount)")]
        PIP[("pip_cache volume (workspace only, never shared offline)")]
    end

    IDE --> DockerCLI
    Compose --> DockerCLI

    DockerCLI -->|"active colima context"| ColimaSock
    ColimaSock --> VM --> Engine
    Engine --> WS
    Engine -.->|"make sandbox-offline"| OFF

    Repo -->|"1. host -> VM (virtiofs)"| MountGate
    MountGate -->|"2a. VM -> workspace (/host-repo:ro seed only)"| WS
    MountGate -->|"2b. VM -> offline (/workspace:ro)"| OFF
    Blocked -.->|"blocked by VM --mount & container bind-mount"| WS

    WS --> WORK
    WS --> DB
    WS --> PIP
    OFF --> DBOFF
    OFF --> OFFOUT
```

## Bypasses Found & Fixed

During iterative security review, **file-by-file `:ro` overlays** on a writable host bind-mount proved bypassable ("whack-a-mole"). Each bypass below was eliminated by design and covered by automated regression tests in [tests/test_container_isolation.py](tests/test_container_isolation.py):

| Bypass Found | Why `:ro` Overlays Failed | How It Is Fixed Now | Regression Test |
| --- | --- | --- | --- |
| **`compose.override.yaml`** | Plain `docker compose up` auto-merges untracked override files created inside a writable repo mount. | **No writable host bind-mount.** `workspace` runs on a named Linux volume (`agent_work:/workspace`), and the host repo is mounted `/host-repo:ro`. | `test_host_repo_blocks_all_escape_bypasses` / `test_offline_repo_blocks_all_escape_bypasses` |
| **`GNUmakefile`** | GNU Make prefers `GNUmakefile` over `Makefile`, hijacking your next `make` on macOS. | Same fix: agent cannot create files in the host repo at all. | Same regression tests (`EROFS` asserted) |
| **Renaming `.git`** | Moving a writable parent `.git` directory aside lets an attacker recreate `.git/hooks/` despite `:ro` sub-mounts inside `.git`. | Same fix: `/host-repo` (and offline `/workspace`) are read-only at the root mountpoint. | Same regression tests (`os.rename` asserts `EROFS`) |
| **Writable `Dockerfile` / `requirements.txt`** | Modifying build inputs injects arbitrary root commands into the next image build. | Same fix: build inputs on the host cannot be modified from either container. | Same regression tests (`EROFS` asserted) |
| **Existing Colima VM keeping `$HOME`** | Earlier `make init` only printed a warning when a VM already existed with default `mounts: []`. | `make check-colima-mounts` (called by `make init`) **fails loudly** if `~/.colima/default/colima.yaml` exposes `$HOME`. | Verified in `Makefile` (`check-colima-mounts`) |
| **Shared `pip_cache` in `sandbox-offline`** | Untrusted offline code could poison wheels/cache later used by the networked container. | Removed `pip_cache` from `sandbox-offline`; offline outputs go to `agent_offline_out:/out`. | Verified in `compose.yaml` |

## Safe Host Review Workflow (`sync-in` -> work -> `fetch-agent`)

Because `workspace` has **no writable host bind-mount**, changes move across the boundary explicitly through Git bundles (which cannot carry `.git/hooks` or untracked `compose.override.yaml` / `GNUmakefile` files):

```bash
# 1. Start Colima (scoped to $PWD, fails loudly on broad mounts), build, and seed agent_work
make init

# 2. Agent edits and commits freely inside /workspace (fast native Linux volume)
make shell

# 3. Pull agent commits back to macOS into a dedicated review branch (does NOT touch main)
make fetch-agent
git diff main...agent/review

# 4. Only merge after reviewing every changed file (including Makefile, compose.yaml, Dockerfile)
git merge agent/review
```

## Threat Model

| Protects against | Does NOT protect against |
| --- | --- |
| Direct container reads/writes of `$HOME`, `~/.ssh`, Keychains, and `/var/run/docker.sock` | Linux kernel or `vz` hypervisor escape vulnerabilities |
| Silent host execution via `compose.override.yaml`, `GNUmakefile`, `.git` rename/hooks, or tampered `Dockerfile`/`requirements.txt` (via named-volume clone + `:ro` host seed) | Malicious changes you **manually approve and merge** from `agent/review` without reading the diff |
| Privilege escalation inside the container (`vscode` UID 1000, `cap_drop: ALL`, `no-new-privileges`, `core=0`) | Data exfiltration over allowed outbound network in `workspace` (no egress proxy/allowlist by default) |
| `pip_cache` poisoning, live DB corruption, or host file writes from `sandbox-offline` | Prompt injection acting within the permissions of an API token you intentionally pass via `-e` |
| Runaway container CPU/RAM usage (`4 CPU / 4 GB` in `workspace`, `2 CPU / 2 GB` in `sandbox-offline`) | Full multi-tenant / hostile malware sandboxing (use dedicated throwaway VMs for that) |

**Why a lightweight VM (`vz`) instead of a heavier stock VM:**
- Minimal Linux VM via Apple's native `Virtualization.framework` (`vz`) with explicit `4 CPU / 6 GB RAM` cap and zero bundled GUI/background daemons (lightweight VM, not a Firecracker-style microVM).
- Explicit socket pinning to `~/.colima/default/docker.sock` (`colima` context) instead of `/var/run/docker.sock`.
- Open-source & auditable.

## Layout

- `compose.yaml` / `Dockerfile` / `.dockerignore` / `requirements.txt` — Hardened Linux container workspace with `agent_work:/workspace`, `/host-repo:ro`, and isolated named volumes.
- `Makefile` — Shortcuts for fail-loudly `init`, `sync-in`, `fetch-agent`, `test`, `test-isolation`, `sandbox-offline`, `backup-db`, and `stop`.
- `.env.example` — Non-secret configuration defaults (prefer short-lived tokens over static secrets).
- `devbox.json` — Optional reproducible Nix environment via Devbox.
- `.devcontainer/` — Dev Container config attaching Antigravity IDE inside the container.
- `.vscode/` — Workspace editor settings and recommended extensions.
- `.github/workflows/ci.yml` — Automated Compose validation, syntax check, unit tests, and **live container isolation & bypass regression tests** in both `workspace` and `sandbox-offline`.
- `.agents/skills/` — Antigravity-discovered skills (see [workspace-ops](.agents/skills/workspace-ops/SKILL.md)).
- `memory/` — Standalone `sqlite-vec` checkpoint/token-log schema (`EMBED_DIM = 8` placeholder; not wired to an agent runtime yet).
- `tests/` — Unit tests (`test_checkpoint_store.py`) and container isolation + bypass regression tests (`test_container_isolation.py`).
- `artifacts/` — Generated reports, exports, and saved outputs.
- `html/` — Standalone HTML pages, dashboards, and previews (including the static snapshot [isolation_explorer.html](html/isolation_explorer.html), which loads Tailwind from gstatic CDN).

## Common Shortcuts

```bash
make init            # Fail-loudly mount check, start Colima, build, seed agent_work, run demo
make sync-in         # Clone /host-repo into /workspace (first run) or git fetch updates
make fetch-agent     # Export agent commits via git bundle to agent/review for inspection
make shell           # Open a bash shell inside workspace (as non-root vscode)
make test            # Syntax check + unit tests inside workspace
make test-isolation  # Run isolation & bypass regression tests in workspace + sandbox-offline
make sandbox-offline # Offline hardened shell (network=none, :ro repo, /out volume, no pip_cache)
make backup-db       # WAL-safe online backup to artifacts/agent_memory_backup.db
make stop            # Stop the container and Colima cleanly
```

## Secretless Temp Tokens (No Static `.env` Secrets)

Inject **short-lived tokens** for a single command from the host:

```bash
docker compose exec -e MY_API_TOKEN="<short-lived-token>" workspace python3 your_script.py
```

## Shutting Down

```bash
make stop
```

> Avoid `docker compose down -v` — the `-v` flag deletes `agent_work`, `agent_memory`, `agent_memory_offline`, `agent_offline_out`, and `pip_cache`.
