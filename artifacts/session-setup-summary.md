# Setup Session Summary — Hardened Dev Container Template

- **Isolation stack**: Colima (`vz` lightweight VM) -> Docker (`compose.yaml`, mount scoped to `.:/workspace:cached`, `:ro` overlays on host-executed configs & Git hooks, named volumes `agent_memory`, `agent_memory_offline`, and `pip_cache`) -> Dev Container (`.devcontainer/devcontainer.json`).
- **Fixes applied**:
  - Created `.devcontainer/devcontainer.json` pointing to `../compose.yaml` (`workspace` service, `/workspace`).
  - Updated `.vscode/settings.json` with `"dev.containers.dockerSocketPath": "~/.colima/default/docker.sock"` and removed host-only `python.defaultInterpreterPath` (kept inside `.devcontainer/devcontainer.json`).
  - Added `wget` and `procps` to `Dockerfile` so Antigravity IDE remote server installation succeeds.
  - Python venv now lives at `/opt/venv` inside the image (with `/etc/profile.d/venv.sh` preserving it in login shells); the older `workspace_venv` named volume was removed.
  - Hardened `workspace` with `cap_drop: [ALL]`, resource limits, and `:ro` mounts for `Makefile`, `compose.yaml`, `.devcontainer`, `.vscode`, `.git/hooks`, and `.git/config`.
  - Hardened `sandbox-offline` with `.:/workspace:ro` (writable `artifacts/` and `html/` only), removed shared `pip_cache`, and separated `agent_memory_offline`.
- **Next steps**:
  - Reopen in Container (`Cmd + Shift + P -> Dev Containers: Reopen in Container`).
  - Optional: pin tool versions in `devbox.json` and run `devbox install` for multi-language reproducibility.
  - Optional: update `EMBED_DIM = 8` in `memory/checkpoint_store.py` to match a real embedding model before storing real vectors.
