---
name: initialize-project-in-irl-beads
description: Set up beads (bd) issue tracking for the current repository on the IRL homelab Dolt service (tailnet only), or repair an existing setup. A script does all of it; the model only relays the report.
argument-hint: "[--prefix <p>] [--database <name>] [--dry-run]"
allowed-tools: Bash(uv run "${CLAUDE_PLUGIN_ROOT}/scripts/irl_beads.py" init --report *), Bash(git status:*), Bash(git diff:*), Read
disable-model-invocation: true
tags:
  function: [engineering, operations]
  scenario: [project-setup, issue-tracking, onboarding]
  custom: [beads, dolt, homelab, deterministic]
---

# Initialize project in IRL beads

The setup has already run. Its report:

!`uv run "${CLAUDE_PLUGIN_ROOT}/scripts/irl_beads.py" init --report $ARGUMENTS 2>&1`

## What to do with the report

Do not redo, re-check or re-explain any step the report shows as done. Reply in at most ten lines:

1. One line: what now works (`bd ready` in this repo), or the `error:` line verbatim.
2. Each `NEXT:` line as a numbered step, unchanged in meaning. They are the only open work.
3. If the report has `ignored:` lines, say which files git ignores and why, in the report's words. Never suggest `git add -f`; the exception line in `.gitignore` is the owner's decision.
4. If the report has `ATTACHED`, lead with it: the database already existed and the owner must confirm it is this project's.
5. If it has `PROBLEMS`, list the indented lines and stop; do not fix them without being asked.

If the report above is empty, or is a shell error rather than `key: value` lines, run the same command yourself once: `uv run "${CLAUDE_PLUGIN_ROOT}/scripts/irl_beads.py" init --report $ARGUMENTS`.

## Rules

- Never commit here. The script leaves its files staged; the repository's own process (branch, review) lands them.
- Never print, read or pass the password. The script moves it from Bitwarden to bd's credentials file by itself.
- The last line is `exit: N`. `exit: 3` means a person must act first (unlock Bitwarden, join the tailnet, install `bd`). Say which, then stop.
- Anything beyond setup (backfilling history, migrating an existing local database, troubleshooting) is the `irl-beads` skill.
