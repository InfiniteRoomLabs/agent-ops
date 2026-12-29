# Testing

How testing works in agent-ops, the standards we hold code to, and the manual
end-to-end checks we haven't automated yet.

The testable surface here is the Python: `plugins/*/scripts/` (the guards and hooks), the
scripts some skills carry, and `tools/`. What agents, skills and commands say is not tested,
but their frontmatter, links, names and pre-approved commands are.

## Running the suite

```bash
uv run pytest                                   # everything
uv run pytest tests/test_changelog_guard.py -q  # one file
```

Config lives in `pyproject.toml`: `testpaths = ["tests"]`, a `pythonpath` with the script
folders of `repo-guards` and `irl` and with `tools`, and a dev dependency group with
`pytest>=8`. `.github/workflows/test.yml` runs the suite on every pull request and on pushes
to `main`. It also runs `claude plugin validate --strict` on the marketplace file and on
each plugin, with a pinned Claude Code version. Run that locally after changing a manifest
or a `hooks.json`:

```bash
for target in . plugins/*/; do claude plugin validate --strict "$target" || break; done
```

## Layout & conventions

- All tests are in the root `tests/`, so they are not shipped with a plugin.
- `tests/test_<script>.py` tests `<script>.py`, whichever plugin it is in. Name mapping: take
  the basename, drop `.py`, replace `-` with `_`, prepend `test_`.
  - `changelog-guard.py` -> `tests/test_changelog_guard.py`
  - `set_version.py` -> `tests/test_set_version.py`
- The library modules in `plugins/repo-guards/scripts/_shared/` use a different convention:
  `tests/test_shared_<name>.py` (e.g. `_shared/git_ops.py` -> `test_shared_git_ops.py`).
- `tests/plugin_layout.py` says where the plugins are. Use it instead of building paths.
- Hyphenated script names can't be imported normally. Load them via
  `importlib.util.spec_from_file_location` -- see the pattern at the top of
  `tests/test_changelog_guard.py`.
- Scripts carry their runtime deps as PEP 723 inline metadata (`# /// script`) so
  `uv run <script>.py` self-resolves. `pyproject.toml` mirrors those deps only so the
  editor's language server can resolve imports.
- Shared fixtures live in `tests/conftest.py`: `git_repo` (inits a repo on `main` with an
  initial commit), `tagged_repo` (adds `v1.0.0`), `repo_with_manifest` (adds a
  `package.json`).
- Renaming a script: rename its test in the same commit. Standard S1 fails otherwise.
- Tests that look at the plugins as a whole:
  - `test_hooks_config.py`: every `hooks.json` -- how each hook is launched, which tool calls
    start it, that its script exists, and that it is in the right plugin.
  - `test_manifests.py`: the marketplace file, the shared version, and the changelog heading
    for it.
  - `test_self_contained.py`: no plugin names a file outside its folder, and each script
    starts from a copy of its plugin alone.
  - `test_plugin_boundaries.py`: no plugin but `irl` names another plugin, its skills or the
    homelab.
  - `test_references.py`: links, full names such as `agency:market-scan`, and the tables in
    `README.md`.
- `test_review_gate.py` runs the `workbench` workflow in Node with stand-in agents. Without
  Node it is skipped, except in CI, where it fails.
- `test_eval_cases.py` checks that the eval cases under `plugins/*/evals/` are complete.
  `claude plugin eval plugins/<name>` runs them. It calls a model on your account, so it is
  not part of the suite.

## Testing hook entrypoints

PreToolUse hooks read a JSON payload on stdin. `tool_name` is `Bash` or `PowerShell`:

```json
{"tool_name": "Bash", "tool_input": {"command": "<the command>"}}
```

Exit `2` blocks the tool call (message goes to stderr); exit `0` allows it. You can drive
a hook directly:

```bash
echo '{"tool_name":"Bash","tool_input":{"command":"git push origin main"}}' \
  | uv run plugins/repo-guards/scripts/changelog-guard.py hook
```

Claude never sees the stderr of a hook that exits `0`. Advice on an allowed call goes to
stdout as one JSON object, printed with `print_context` from `_shared/hook_io.py`;
assert on the parsed object. Read payloads with that module's `read_stdin` or
`read_shell_call`, which decode UTF-8 on every platform.

## Testing standards

The bar for all Python here. S1 is a test in the suite (see below); the rest are
enforced in review.

- **S1 - Coverage.** Every script in a plugin or in `tools/` has its `tests/test_<name>.py`.
  S1 enforces *existence*, not quality -- a stub test passes it but fails S2-S4 in
  review.
- **S2 - Pure core, thin adapter.** Put logic in functions that return data or
  `(bool, str)` (e.g. `evaluate`, `evaluate_push`). Keep the commands (`hook`, `check`) as
  thin wrappers. Test the core directly.
- **S3 - Hook exit-code contract.** `0` allows, `2` blocks, the block message goes to
  stderr. Test both paths.
- **S4 - Hermetic & deterministic.** Automated tests do no network, use no real remote,
  and never depend on the current working directory or the wall clock. Pass `root=`,
  inject `today=`, inject collaborator functions (e.g. the `runner` of
  `irl_beads.cmd_init`).
  Anything that needs a network or a real remote belongs in Manual Tests below.
- **S5 - Manual tests are tracked debt.** Each manual entry names what blocks its
  automation and the trigger that would let it become a pytest case.

### How S1 enforcement works (and how to opt out)

`test_every_script_has_a_test_file` in `tests/test_hooks_config.py` fails for each script
without a `tests/test_<name>.py`. Modules in `_shared/` are not covered by it.

To exempt a genuinely test-free script, add its name to `UNTESTED_ON_PURPOSE` in that file
with a one-line reason.

## Manual tests

End-to-end checks that aren't automated yet. Run them by hand against throwaway repos on
`/dev/shm` (tmpfs). Promote an entry to a pytest case once the blocker named below is
gone.

New manual tests use the `manual-test` skill's format (`tests/manual/MT-<nnn>-<slug>.md` plus a `.results` log). Every release needs a passed run of each; see `.claude/rules/release.md`.

M1 below predates that format. The guards were reworked for 2.0 and M1 stayed here, with only the path of the script updated. It has no `.results` file, so the release step does not ask for it: run it by hand when `changelog-guard` or `git_ops.py` changed. It still has to move to `tests/manual/`.

### M1 - changelog-guard push protection (real repo + remote)

**Purpose:** confirm the `hook` entrypoint blocks a real push to a protected branch when
no `CHANGELOG.md` is tracked, and allows it (and a real `git push` to a bare remote
succeeds) once `CHANGELOG.md` is committed. Covers the clone -> branch -> merge -> push
gap that the push guard closed.

**Blocks automation:** needs a real remote and a real `git push`, which S4 forbids in the
suite. **Promote when:** a hermetic bare-remote fixture exists in `conftest.py`.

```bash
#!/usr/bin/env bash
set -euo pipefail
GUARD="$PWD/plugins/repo-guards/scripts/changelog-guard.py"  # start in a clone of this repository
WORK=$(mktemp -d -p /dev/shm changelog-guard.XXXXXX)
trap 'rm -rf "$WORK"' EXIT

git init -q --bare "$WORK/remote.git"
git clone -q "$WORK/remote.git" "$WORK/repo"
cd "$WORK/repo"
git config user.email t@t.co && git config user.name T
echo "# demo" > README.md && git add README.md && git commit -qm "init"
git branch -M main

run_hook() {  # $1 = command; prints ALLOWED or "BLOCKED rc=N"
  echo "{\"tool_name\":\"Bash\",\"tool_input\":{\"command\":\"$1\"}}" \
    | uv run "$GUARD" hook && echo "ALLOWED" || echo "BLOCKED rc=$?"
}

echo "== push main, no tracked CHANGELOG (expect BLOCKED rc=2) =="
run_hook "git push origin main"
echo "== push feature branch (expect ALLOWED) =="
run_hook "git push origin feature/x"
echo "== delete :main (expect ALLOWED) =="
run_hook "git push origin :main"

echo "== commit CHANGELOG, then push main (expect ALLOWED) =="
# committing the example template is fine here -- we test the guard, not the content
git add CHANGELOG.md && git commit -qm "docs: changelog"   # template generated by first block
run_hook "git push origin main"

echo "== real push to bare remote (expect success) =="
git push -q origin main && echo "PUSH OK"
git -C "$WORK/remote.git" log --oneline -1
```

**Expected:** case 1 prints `BLOCKED rc=2`; feature-branch and delete cases print
`ALLOWED`; after committing the generated `CHANGELOG.md`, the push case prints `ALLOWED`
and the real push prints `PUSH OK` with the remote showing the commit.
