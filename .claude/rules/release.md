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

**Merging to `main` is what ships.** The marketplace is read from `main`, and users get an update when the version in a manifest changes, a pre-release included. The tags only mark it.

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

2. In `CHANGELOG.md`, turn `## [Unreleased]` into `## [2.1.0] - YYYY-MM-DD`. A pre-release may stay under `[Unreleased]`. A test fails when the heading is missing. (Headings before 2.0 have an `agency-` prefix; do not use it again.)
3. Run the checks:

   ```bash
   uv run pytest
   for target in . plugins/*/; do claude plugin validate --strict "$target"; done
   ```

4. Commit as `release: v2.1.0`, and merge to `main` by pull request.
5. On the merged `main`, tag every plugin. Add `--dry-run` first to see what it would do.

   ```bash
   for name in core repo-guards irl workbench agency; do claude plugin tag "plugins/$name" --push; done
   ```

   This makes tags such as `core--v2.1.0`. Tags from 1.x are `v1.31.2`.

## Changelog entries

Write entries under `## [Unreleased]` in Keep a Changelog sections, for someone who uses the plugins. Name the plugin when it is not obvious.
