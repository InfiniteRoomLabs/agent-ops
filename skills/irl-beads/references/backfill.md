# Backfilling issues from a repository's history

Goal: closed issues for work that was done, open issues for what is outstanding, each with its original dates and its evidence. The scripts do the reading, slicing, id assignment and import; models only judge what a unit of work is.

This file is read as plain text, so `${CLAUDE_PLUGIN_ROOT}` is not filled in here: use the full script path as the skill's table shows it, in quotes.

## Steps

1. `uv run "${CLAUDE_PLUGIN_ROOT}/scripts/irl_beads_history.py" digest` reads every commit on every branch, every pull request (through `gh`), code markers still in the tree, and this project's Claude Code sessions (owner prompts and end-of-turn reports only, credential-shaped strings redacted). It writes `chunk-NNN.md` files of about 60 KB under `<git-dir>/irl-beads/` and prints how many. Nothing there is tracked by git; never copy it into the repo.
2. Dispatch one `agency:engineering:beads-backfill-analyst` subagent per chunk, all in one message. The whole brief is: the chunk path, the candidates path the digest printed, and the issue prefix. Three chunks or fewer: read them yourself instead.
3. `uv run "${CLAUDE_PLUGIN_ROOT}/scripts/irl_beads_history.py" import --dry-run` validates and prints counts and every rejected candidate. Fix the candidates file, not the script.
4. `uv run "${CLAUDE_PLUGIN_ROOT}/scripts/irl_beads_history.py" import` loads them. An id is a hash of the candidate's `key` (children are `<parent>.<n>`), and every id handed out is kept in `id-map.json` beside the chunks, so running it again, with candidates added or removed, updates the same issues. A new `digest` moves the old candidates file aside.
5. `bd list --label backfill --status open | head -30`, then tell the owner the counts and the top open items.

## Candidate format (one JSON object per line)

```json
{"key": "dns/split-zone", "title": "Serve lab zones through Split DNS", "type": "task", "status": "closed", "created": "2026-03-02", "closed": "2026-03-09", "close_reason": "merged in PR #12", "priority": 2, "parent": "dns", "labels": ["area:dns"], "description": "What and why, two to five sentences.", "evidence": ["PR #12", "commit a1b2c3d4e5", "session 0ac128e2"]}
```

- `key` is a stable slug, `<area>/<thing>`. The same work seen in two chunks must get the same key: the importer merges them and unions the evidence. Epics are `type: epic` with key `<area>`; children name it in `parent`.
- `status` is `open` or `closed`. Closed needs `closed`. Abandoned work is closed with `close_reason` saying so and label `abandoned`.
- Dates are the earliest and latest evidence dates, not today.
- Priority 0 to 4; reserve 0 and 1 for live exposure or data-loss risk.

## What was learned doing this at scale

- A reconstruction is only as good as its verification. For a large repo, a second pass re-checks every open candidate against the current tree (is it really still undone?) before import; open issues about live systems are checked read-only on the system. Unchecked ones keep the label `needs-verification`.
- Session timestamps are UTC; late-evening work can land a day later.
- Do not read sessions from other project folders unless the owner names them.
- Over about twenty chunks, use a workflow (find, consolidate per area, verify, import) rather than hand-dispatching; ask the owner first, it is a large spend.
- Record the run in the repository as a dated doc with counts only. The chunks and candidates stay out of the repo.
