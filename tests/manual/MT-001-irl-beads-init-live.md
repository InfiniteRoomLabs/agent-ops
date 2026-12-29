# MT-001 -- irl_beads.py init leaves a real repository private, uncommitted and connected

Added in 1.31.0 for the `/initialize-project-in-irl-beads` command (guards the sequence around the real `bd init`: its auto-commits are undone, the Dolt remote it adds is removed, bare `bd` connects; offline half: `tests/test_irl_beads.py`, which drives the same sequence through a fake runner).

- **Runner:** human, or a Claude Code session; every step is Bash.
- **Placeholders:** none. The repository and database are throwaway and named `irl-beads-selftest-live` / `irl_beads_selftest_live`.
- **Live budget:** 5 calls against the Dolt service (steps 2, 4, 5, 6, 7), 0 navigations. No retries, no polling, no loops. Do not run `bd` against any other workspace inside a run except in step 7.
- **Automate when:** a hermetic `dolt sql-server` fixture exists in `conftest.py` (bd and dolt binaries available to the suite).
- **Preconditions:** on the tailnet; `bd` on PATH; the service password in bd's credentials file (`irl_beads.py status` shows `credentials: present`); a second IRL beads workspace exists for step 7; `$W` is an empty scratch directory outside any repository; `$S` is this repository's `plugins/irl/scripts/` directory.

## Steps

### 1. Make a throwaway repository with a git remote
Do (Bash): `mkdir -p "$W/irl-beads-selftest-live" && cd "$W/irl-beads-selftest-live" && git init -q -b main . && git -c user.name=T -c user.email=t@example.invalid commit -q --allow-empty -m init && git remote add origin git@github.com:example-org/irl-beads-selftest-live.git`
Expect: exit 0
Record: nothing

### 2. Initialize (live 1)
Do (Bash): `cd "$W/irl-beads-selftest-live" && uv run "$S/irl_beads.py" init`
Expect: exit 0; output has `private: ok`, `connection: ok`, a `dolt-remote: removed` line and a `bd-auto-commits:` line; `ATTACHED` -> BLOCKED (a leftover database from an earlier run; do step 7, start again); `not reachable` or `MISSING` -> BLOCKED.
Record: `init=ok remote=removed commits=undone`

### 3. Nothing was committed
Do (Bash): `cd "$W/irl-beads-selftest-live" && git log --oneline | wc -l && git status --short | grep -c '^A'`
Expect: first number `1`, second number `ge5` (bd's files staged, not committed) -> else FAIL
Record: `git=clean`

### 4. Rerun is a repair, not a second init (live 2)
Do (Bash): `cd "$W/irl-beads-selftest-live" && uv run "$S/irl_beads.py" init`
Expect: exit 0; `private: ok`; no `bd-auto-commits` line; no `ATTACHED` line
Record: `rerun=ok`

### 5. Bare bd works (live 3)
Do (Bash): `cd "$W/irl-beads-selftest-live" && bd create --title selftest --description x --type task -p 4`
Expect: exit 0, one line matching `Created issue: bsl-`
Record: `bd=ok`

### 6. Verify (live 4)
Do (Bash): `cd "$W/irl-beads-selftest-live" && uv run "$S/irl_beads.py" verify`
Expect: exit 0 with `private: ok`
Record: `verify=ok`

### 7. Drop the throwaway database from another workspace (live 5)
Do (Bash): `cd <another IRL beads workspace> && bd sql 'DROP DATABASE irl_beads_selftest_live'`
Expect: exit 0. Running it from the throwaway workspace itself does not work: the next `bd` call there recreates the database.
Record: `cleanup=ok`

## Result

Append one line to `tests/manual/MT-001-irl-beads-init-live.results`:
`ts= test=MT-001 repo=agent-ops result= version= build= runner= live= failed= init= remote= commits= git= rerun= bd= verify= cleanup= [note=""]`
