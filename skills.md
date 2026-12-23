# Workspace Skills Index

This file documents the workspace skills and conventions used by Antigravity inside this repository.
Executable skill definitions live under `.agents/skills/<name>/SKILL.md` so Antigravity discovers them automatically.

## Available Skills

- **`workspace-ops`** ([.agents/skills/workspace-ops/SKILL.md](.agents/skills/workspace-ops/SKILL.md))
  - Run commands inside the isolated Colima + Docker workspace container.
  - Record and resume prompt-chain checkpoints, token usage, and LLM summaries using `memory/checkpoint_store.py` (`sqlite-vec`).
  - Save generated reports under `artifacts/` and HTML views under `html/`.
