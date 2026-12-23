---
name: workspace-ops
description: Use when working inside agent-workspace to run isolated commands via Colima/Docker, save or resume sqlite-vec checkpoints, or write outputs to artifacts/ and html/.
---

# Workspace Ops

1. **Isolation first**: Run builds, scripts, and package installs inside the `workspace` container (`docker compose exec workspace ...`), never mutating the host OS.
2. **Git discipline**: Make edits on a branch and review `git diff` before merging.
3. **Checkpoint & resume**: Store prompt-chain state, token usage, and summaries in `memory/checkpoint_store.py` (backed by `sqlite-vec` on the `agent_memory` Docker volume at `/data/memory/agent_memory.db`).
4. **Outputs**:
   - Write reports, logs, and exported summaries to `artifacts/`.
   - Write standalone HTML pages and dashboards to `html/`.
