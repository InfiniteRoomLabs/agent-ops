---
name: irl-beads
description: Use when a repository tracks work in beads (bd) on the IRL homelab Dolt service, or should - setting a project up, bd reporting access denied or cannot connect, backfilling issues from a repo's history, or moving a local beads database to the homelab. Scripts do the work; this skill says which one to run.
allowed-tools: Bash(uv run "${CLAUDE_PLUGIN_ROOT}/scripts/irl_beads.py" status *), Bash(uv run "${CLAUDE_PLUGIN_ROOT}/scripts/irl_beads.py" verify *), Bash(uv run "${CLAUDE_PLUGIN_ROOT}/scripts/irl_beads.py" init --dry-run *), Bash(uv run "${CLAUDE_PLUGIN_ROOT}/scripts/irl_beads_history.py" import --dry-run *), Bash(bd ready), Bash(bd ready --json), Bash(bd show *), Bash(bd search *), Bash(bd list *), Bash(bd prime --export), Read, Glob, Grep, Agent
tags:
  function: [engineering, operations]
  scenario: [project-setup, issue-tracking, history-backfill]
  custom: [beads, dolt, homelab, deterministic]
---

# IRL beads

Issues live in a Dolt sql-server on the homelab, one database per project, reachable on the tailnet only. Repositories are public; the issue database is not. Every tool below is a script, so run it and read its report. Do not rebuild a step by hand in shell.

Run each command as written here, quotes included.

| Need | Run | Reads |
|---|---|---|
| Where does this project stand | `uv run "${CLAUDE_PLUGIN_ROOT}/scripts/irl_beads.py" status` | 4 lines |
| Set up, or repair, a project | `/initialize-project-in-irl-beads` (owner types it) or `uv run "${CLAUDE_PLUGIN_ROOT}/scripts/irl_beads.py" init` (preview: `uv run "${CLAUDE_PLUGIN_ROOT}/scripts/irl_beads.py" init --dry-run`) | the report; act only on `NEXT:` lines |
| Password missing or rotated | `uv run "${CLAUDE_PLUGIN_ROOT}/scripts/irl_beads.py" login` | never prints the value |
| Is the setup still private | `uv run "${CLAUDE_PLUGIN_ROOT}/scripts/irl_beads.py" verify` | `private: ok` or a problem list |
| Backfill issues from history | [references/backfill.md](references/backfill.md); the script is `uv run "${CLAUDE_PLUGIN_ROOT}/scripts/irl_beads_history.py" digest`, then `uv run "${CLAUDE_PLUGIN_ROOT}/scripts/irl_beads_history.py" import --dry-run` | only when asked |
| Move a local beads database here | [references/migrate.md](references/migrate.md) | only when asked |

## Working with issues

`bd ready` (what to do next), `bd show <id>`, `bd update <id> --claim`, `bd close <id> --reason "..."`, `bd create --title "..." --description "..." --type task|bug|feature -p 0-4`, `bd dep add <issue> <depends-on>`, `bd search <text>`. `bd prime --export` prints the full reference; load it only when one of those is not enough.

## Rules the hooks enforce

- No `bd dolt push`, no Dolt remote, no `sync.remote`, no JSONL export into the repo. `bd init` proposes the git remote as a Dolt remote by itself; the init script removes it and takes back the commits bd makes on its own.
- No `bd edit` (it opens an editor and an agent hangs). Use `bd update`.
- A blocked command the owner really asked for is rerun with `IRL_BEADS_OVERRIDE=1` in front.

## When a report says a person must act (exit 3)

| Report line | Tell the owner |
|---|---|
| `credentials: MISSING` | Unlock Bitwarden, then rerun. The password is item `dolt-beads-beads-password`. |
| `... is not reachable` | This machine is not on the tailnet (`tailscale status`). |
| `bd is not on PATH` | Install beads (mise: `github:gastownhall/beads`). |
| `already has a beads database elsewhere` | That is a migration: references/migrate.md. |

Never read, print or pass the password yourself, and never put it in a command line.
