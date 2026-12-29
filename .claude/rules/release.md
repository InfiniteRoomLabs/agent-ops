---
paths:
  - "plugins/*/.claude-plugin/**"
  - ".claude-plugin/**"
  - ".version-guard.yaml"
  - "tools/set_version.py"
  - "CHANGELOG.md"
---

# Versions and releases

The five plugins share one version. It is in their `plugin.json` files and nowhere else: not in `marketplace.json`, and `pyproject.toml` stays at `0.0.0`. Never edit it by hand.

**Merging to `main` is what ships.** The marketplace is read from `main`, and users get an update when the version in a manifest changes, a pre-release included. The tags only mark it. So a release candidate stays on its branch until it has been tested; try it from there with `claude --plugin-dir plugins/<name>`.

## Which number

- `major`: something users call or rely on goes away or changes its name, its plugin or its contract (a removed skill, a renamed agent, a hook that blocks more by design).
- `minor`: something new that changes nothing existing.
- `patch`: a fix, a text change, or internal work no user sees.
- `<version>-rc.<n>`: a build to try before the real one.

## Steps

1. Write the version into the five manifests:

   ```bash
   uv run tools/set_version.py 2.1.0
   ```

2. In `CHANGELOG.md`, turn `## [Unreleased]` into `## [2.1.0] - YYYY-MM-DD`. A pre-release may stay under `[Unreleased]`. A test fails when the heading is missing. (Headings before 2.0 have an `agency-` prefix; do not use it again.) If the text below the heading calls the version a release candidate, take that sentence out of the final release.
3. Run the checks:

   ```bash
   uv run pytest
   for target in . plugins/*/; do claude plugin validate --strict "$target" || break; done
   ```

4. Run the manual tests with the `repo-guards:manual-test` skill (load it with `claude --plugin-dir plugins/repo-guards`). Every `tests/manual/MT-*.md` needs a last line in its `.results` file with `result=PASS` or `result=SKIP` and this version. `release-prep` refuses a release without it. A test that fails or was not run stops the release.
5. Commit as `release: v2.1.0`, with the `.results` files, and merge to `main` by pull request.
6. On the merged `main`, tag every plugin. The command tags whatever is checked out, so switch first. Use `--dry-run` in place of `--push` to see what it would do.

   ```bash
   git switch main && git pull --ff-only &&
   for name in core repo-guards irl workbench agency; do
     claude plugin tag "plugins/$name" --push || break
   done
   ```

   This makes tags such as `core--v2.1.0`. Tags from 1.x are `v1.31.2`. If it stops part-way, fix the cause and run it for the remaining plugins only: it refuses a tag that exists.

## Changelog entries

Write entries under `## [Unreleased]` in Keep a Changelog sections, for someone who uses the plugins. Name the plugin when it is not obvious.
