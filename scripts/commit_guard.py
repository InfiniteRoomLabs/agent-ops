# /// script
# dependencies = []
# ///
"""Guard against committing files that should be gitignored.

Usage:
  Human:  uv run commit_guard.py check
  Hook:   uv run commit_guard.py pre   (reads PreToolUse JSON from stdin)
          uv run commit_guard.py post  (reads PostToolUse JSON from stdin)
  List:   uv run commit_guard.py rules (print the active patterns table)
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from fnmatch import fnmatch
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from collections.abc import Callable

sys.path.insert(0, str(Path(__file__).parent))
from _shared.git_ops import (  # noqa: E402
    UNREADABLE_REPO_MESSAGE,
    get_repo_root,
    get_staged_files,
    resolve_repo_roots,
    runs_git_command,
)
from _shared.hook_io import print_context, read_shell_call  # noqa: E402

MAX_WARNINGS = 10  # warning lines `post` puts in Claude's context

# ---------------------------------------------------------------------------
# Patterns table -- edit this to add ignored-path checks
# ---------------------------------------------------------------------------


class IgnoredPattern(NamedTuple):
    """A single ignored-path pattern. (A NamedTuple because importing
    `dataclasses` costs tens of milliseconds on every git command.)

    pattern:    fnmatch glob. Trailing '/' means directory (match any path
                component). No trailing '/' means match the basename.
    ecosystem:  Human-readable label for output grouping.
    message:    Optional custom message. Falls back to generic if empty.
    requires:   Optional predicate (root: Path -> bool). When set, the pattern
                only flags violations if the predicate returns True for the
                current repo root. Used to gate ambiguous patterns like
                'packages/' on real ecosystem evidence.
    """

    pattern: str
    ecosystem: str
    message: str = ""
    requires: Callable[[Path], bool] | None = None


# ---------------------------------------------------------------------------
# Repo-context detectors -- distinguish ambiguous directory names by scanning
# tracked + working files for ecosystem markers.
# ---------------------------------------------------------------------------


_DOTNET_GLOBS = (
    "*.csproj",
    "*.fsproj",
    "*.vbproj",
    "*.sln",
    "global.json",
    "NuGet.Config",
    "nuget.config",
    "packages.config",
    "Directory.Build.props",
    "Directory.Build.targets",
)

_JS_WORKSPACE_FILES = (
    "pnpm-workspace.yaml",
    "pnpm-workspace.yml",
    "lerna.json",
    "nx.json",
    "turbo.json",
    "rush.json",
)

_JAVA_MANIFESTS = (
    "build.gradle",
    "build.gradle.kts",
    "settings.gradle",
    "settings.gradle.kts",
    "pom.xml",
    "gradlew",
    "mvnw",
    "gradle.properties",
    "gradle-wrapper.properties",
)


def _git_ls_files(root: Path) -> list[str]:
    """Return tracked files in the repo, or empty list on failure."""
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "ls-files"],
            capture_output=True,
            text=True,
            check=False,
        )
    except (FileNotFoundError, OSError):
        return []
    if result.returncode != 0:
        return []
    return [line for line in result.stdout.splitlines() if line]


def _has_dotnet_evidence(root: Path) -> bool:
    """True when the repo shows real .NET project signals.

    Looks for project/solution manifests anywhere in the tracked tree, plus
    quick filesystem checks at the root. Catches '<packages>' references in
    .csproj files so legacy package-restore layouts still flag.
    """
    for name in _DOTNET_GLOBS:
        if list(root.glob(name)):
            return True
    tracked = _git_ls_files(root)
    for tracked_path in tracked:
        basename = Path(tracked_path).name
        for glob in _DOTNET_GLOBS:
            if fnmatch(basename, glob):
                return True
    # Inspect any *.csproj for legacy <packages> element which signals
    # the old NuGet packages.config restore layout (uses 'packages/' dir).
    for tracked_path in tracked:
        if tracked_path.endswith(".csproj"):
            try:
                content = (root / tracked_path).read_text(
                    encoding="utf-8", errors="ignore"
                )
            except OSError:
                continue
            if re.search(r"<packages\b", content):
                return True
    return False


def _has_js_workspace_evidence(root: Path) -> bool:
    """True when the repo uses a JS/TS package-based workspace layout."""
    for name in _JS_WORKSPACE_FILES:
        if (root / name).exists():
            return True
    pkg_json = root / "package.json"
    if pkg_json.exists():
        try:
            data = json.loads(pkg_json.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False
        if isinstance(data, dict) and "workspaces" in data:
            return True
    return False


def _has_java_evidence(root: Path) -> bool:
    """True when the repo shows real Gradle/Maven project signals.

    Looks for build manifests anywhere in the tracked tree, plus quick
    filesystem checks at the root. Disambiguates Java's 'build/' output
    directory from non-Java repos that use 'build/' for shell scripts,
    Docker build contexts, CI helpers, etc.
    """
    for name in _JAVA_MANIFESTS:
        if (root / name).exists():
            return True
        # Multi-module: manifest can live under any module dir.
        if list(root.glob(f"**/{name}")):
            return True
    tracked = _git_ls_files(root)
    for tracked_path in tracked:
        basename = Path(tracked_path).name
        if basename in _JAVA_MANIFESTS:
            return True
    return False


def _build_dir_predicate(root: Path) -> bool:
    """Flag 'build/' only when Gradle/Maven signals exist.

    Reasoning: 'build/' is the canonical Gradle output directory, but many
    non-Java repos use 'build/' for shell scripts, Docker build contexts,
    or CI helpers (e.g. amborle/featmap which ships build/build_webapp.sh).
    The basename alone cannot disambiguate.
    """
    return _has_java_evidence(root)


def _packages_dir_predicate(root: Path) -> bool:
    """Flag 'packages/' only when .NET signals exist and JS workspace doesn't.

    Reasoning: 'packages/' is the canonical workspace source root in
    pnpm/yarn/lerna/nx/turborepo monorepos. It is also the legacy NuGet
    package-restore directory. The basename alone cannot disambiguate. So:

      - JS workspace evidence present  -> never flag (workspace source).
      - .NET evidence present          -> flag (legacy NuGet artifact dir).
      - Neither                        -> do not flag (avoid false positives).
    """
    if _has_js_workspace_evidence(root):
        return False
    return _has_dotnet_evidence(root)


PATTERNS: list[IgnoredPattern] = [
    # Python
    IgnoredPattern("__pycache__/", "Python"),
    IgnoredPattern(".venv/", "Python"),
    IgnoredPattern("venv/", "Python"),
    IgnoredPattern(".eggs/", "Python"),
    IgnoredPattern("*.egg-info/", "Python"),
    # Node
    IgnoredPattern("node_modules/", "Node"),
    IgnoredPattern(".npm/", "Node"),
    IgnoredPattern(".yarn/cache/", "Node"),
    # Ruby (must be before PHP 'vendor/' to avoid shadowing)
    IgnoredPattern("vendor/bundle/", "Ruby"),
    # PHP
    IgnoredPattern("vendor/", "PHP"),
    # Rust
    IgnoredPattern("target/", "Rust"),
    # Java / JVM
    IgnoredPattern(".gradle/", "Java"),
    IgnoredPattern(
        "build/",
        "Java",
        message=(
            "'build/' looks like a Gradle output directory. "
            "Add 'build/' to .gitignore and unstage."
        ),
        requires=_build_dir_predicate,
    ),
    # .NET
    IgnoredPattern("bin/", ".NET"),
    IgnoredPattern("obj/", ".NET"),
    IgnoredPattern(
        "packages/",
        ".NET",
        message=(
            "'packages/' looks like a legacy NuGet package-restore directory. "
            "Add 'packages/' to .gitignore and unstage."
        ),
        requires=_packages_dir_predicate,
    ),
    # General
    IgnoredPattern(".env", "General"),
    IgnoredPattern(".DS_Store", "General"),
    IgnoredPattern("Thumbs.db", "General"),
    IgnoredPattern("*.log", "General"),
]

# ---------------------------------------------------------------------------
# Matching logic
# ---------------------------------------------------------------------------


def matches(file_path: str, pattern: str) -> bool:
    """Match a pattern against a staged file path.

    If the pattern ends with '/', strip the slash and check if any path
    component (directory segment) matches via fnmatch. This handles both
    plain names ('vendor/') and globs ('*.egg-info/').

    For multi-segment directory patterns ('vendor/bundle/', '.yarn/cache/'),
    check if the pattern appears as a contiguous path prefix or subsequence.

    Otherwise, fnmatch against the basename.
    """
    if pattern.endswith("/"):
        dir_pattern = pattern.rstrip("/")
        if "/" in dir_pattern:
            normalized = Path(file_path).as_posix()
            return (
                fnmatch(normalized, f"{dir_pattern}/*")
                or fnmatch(normalized, f"*/{dir_pattern}/*")
            )
        parts = Path(file_path).parts
        return any(fnmatch(part, dir_pattern) for part in parts)
    return fnmatch(Path(file_path).name, pattern)


def find_violations(
    staged_files: list[str],
    root: Path | None = None,
) -> list[tuple[str, IgnoredPattern]]:
    """Return (file_path, matched_pattern) for every staged file that matches.

    Patterns with a `requires` predicate are evaluated once per repo and
    skipped when the predicate returns False.
    """
    if root is None:
        root = get_repo_root()
    predicate_cache: dict[int, bool] = {}
    violations: list[tuple[str, IgnoredPattern]] = []
    for filepath in staged_files:
        for pat in PATTERNS:
            if not matches(filepath, pat.pattern):
                continue
            if pat.requires is not None:
                key = id(pat.requires)
                if key not in predicate_cache:
                    try:
                        predicate_cache[key] = bool(pat.requires(root))
                    except Exception:
                        predicate_cache[key] = False
                if not predicate_cache[key]:
                    continue
            violations.append((filepath, pat))
            break  # one match per file is enough
    return violations


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


def post() -> int:
    """PostToolUse hook: warn if staged files match ignored patterns after git add."""
    try:
        command, cwd, powershell = read_shell_call()
    except ValueError:
        return 0

    if not runs_git_command(command, "add", powershell):
        return 0

    warnings: list[str] = []
    for root in resolve_repo_roots(command, cwd, "add", powershell):
        staged = get_staged_files(root) if root else []
        if not staged:
            continue
        for filepath, pat in find_violations(staged, root):
            msg = pat.message or (
                f"'{filepath}' is a typically gitignored path ({pat.ecosystem}). "
                f"Consider adding '{pat.pattern}' to .gitignore and unstaging."
            )
            warnings.append(f"[commit-guard] WARNING: {msg}")

    warnings = list(dict.fromkeys(warnings))  # custom messages name no file
    extra = len(warnings) - MAX_WARNINGS
    if extra > 0:
        warnings[MAX_WARNINGS:] = [f"[commit-guard] ... and {extra} more."]
    print_context("PostToolUse", warnings)
    return 0


def pre() -> int:
    """PreToolUse hook: block commit if staged files match ignored patterns."""
    try:
        command, cwd, powershell = read_shell_call()
    except ValueError:
        return 0

    if not runs_git_command(command, "commit", powershell):
        return 0

    # Every repo the commit may run in is judged; the stricter result wins
    # (an optional `cd X; git commit` hop may leave git in the session repo).
    roots = resolve_repo_roots(command, cwd, "commit", powershell)
    lines: list[str] = []
    for root in roots:
        if root is None:
            continue
        staged = get_staged_files(root)
        where = f"{root}: " if len(roots) > 1 else ""
        lines.extend(
            f"  - {where}{fp} ({pat.ecosystem}: {pat.pattern})"
            for fp, pat in find_violations(staged, root)
        )
    if not lines:
        if None in roots:
            note = UNREADABLE_REPO_MESSAGE.format(guard="commit", what="commit")
            print_context("PreToolUse", [note])
        return 0

    print(
        "BLOCKED: Commit includes paths that should be gitignored:\n"
        + "\n".join(lines)
        + "\n\nAdd these patterns to .gitignore and unstage the files before committing.",
        file=sys.stderr,
    )
    return 2


def check() -> int:
    """Check if any currently staged files match ignored patterns."""
    staged = get_staged_files()
    if not staged:
        print("No files staged.")
        return 0

    violations = find_violations(staged)
    if not violations:
        print(f"All {len(staged)} staged file(s) look clean.")
        return 0

    lines = [f"  - {fp} ({pat.ecosystem}: {pat.pattern})" for fp, pat in violations]
    print(
        "Staged files that should be gitignored:\n"
        + "\n".join(lines)
        + "\n\nAdd these patterns to .gitignore and unstage the files before committing.",
    )
    return 1


def rules() -> int:
    """Print the active ignored-path patterns table."""
    current_eco = ""
    for pat in PATTERNS:
        if pat.ecosystem != current_eco:
            if current_eco:
                print("")
            print(f"  {pat.ecosystem}:")
            current_eco = pat.ecosystem
        note = f"  ({pat.message})" if pat.message else ""
        print(f"    {pat.pattern}{note}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    commands = parser.add_subparsers(dest="name", required=True)
    handlers = {"post": post, "pre": pre, "check": check, "rules": rules}
    for name, handler in handlers.items():
        commands.add_parser(name, help=handler.__doc__)
    return handlers[parser.parse_args(argv).name]()


if __name__ == "__main__":
    sys.exit(main())
