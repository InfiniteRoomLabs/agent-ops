# /// script
# dependencies = ["semver>=3.1.3", "pyyaml>=6"]
# ///
"""Guard against version mismatches between manifests, tags, and CHANGELOG.

Usage:
  Human:  uv run version_guard.py check [--project-dir .]
  Hook:   uv run version_guard.py hook  (reads JSON from stdin)

The hook starts on every git command, so yaml, semver and tomllib are imported
where they are used: most runs need none of them.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple

if TYPE_CHECKING:
    import semver

sys.path.insert(0, str(Path(__file__).parent))
from _shared.dotted import resolve_dotted  # noqa: E402
from _shared.git_ops import (  # noqa: E402
    PROTECTED_BRANCHES_DEFAULT,
    STAGING_SEPARATION_MESSAGE,
    UNREADABLE_REPO_MESSAGE,
    get_current_branch,
    get_latest_tag,
    resolve_repo_roots,
    runs_git_command,
    stages_at_commit_time,
)
from _shared.hook_io import print_context, read_shell_call  # noqa: E402

# -- Models --


class ManifestSpec(NamedTuple):
    path: str
    field: str | None = "version"


class VersionGuardConfig(NamedTuple):
    manifests: list[ManifestSpec] = []  # never mutated
    protected_branches: str = PROTECTED_BRANCHES_DEFAULT
    strategy: str = "manifest-only"
    changelog: str = "CHANGELOG.md"
    tag_prefix: str = "v"
    release_pattern: str = r"^(release:|chore\(release\):)"
    base_version: str | None = None


# -- Config loading --

COMMITLINT_GLOBS = [
    ".commitlintrc",
    ".commitlintrc.json",
    ".commitlintrc.yaml",
    ".commitlintrc.yml",
    ".commitlintrc.js",
    ".commitlintrc.cjs",
    ".commitlintrc.mjs",
    ".commitlintrc.ts",
    "commitlint.config.js",
    "commitlint.config.cjs",
    "commitlint.config.mjs",
    "commitlint.config.ts",
]


def _known_strings(raw: Any, model: Any, nullable: str) -> dict[str, Any]:
    """The keys of `raw` that `model` knows; unknown keys are ignored. Raises
    ValueError unless each value is a string (or null, for `nullable`)."""
    if not isinstance(raw, dict):
        raise ValueError(f".version-guard.yaml: expected a mapping, got {raw!r}")
    known = {k: v for k, v in raw.items() if k in model._fields and k != "manifests"}
    for key, value in known.items():
        if not isinstance(value, str) and not (value is None and key == nullable):
            raise ValueError(f".version-guard.yaml: {key} must be a string, got {value!r}")
    return known


def parse_config(raw: Any) -> VersionGuardConfig:
    """Config from the parsed YAML document. A wrong shape raises, which the
    hook turns into a non-blocking error."""
    values = _known_strings(raw, VersionGuardConfig, nullable="base_version")
    manifests = raw.get("manifests", [])
    if not isinstance(manifests, list):
        raise ValueError(".version-guard.yaml: manifests must be a list")
    specs = [ManifestSpec(**_known_strings(m, ManifestSpec, nullable="field")) for m in manifests]
    return VersionGuardConfig(manifests=specs, **values)


def load_config(project_dir: Path) -> VersionGuardConfig:
    """Load config from .version-guard.yaml, with auto-detection fallbacks."""
    config_path = project_dir / ".version-guard.yaml"

    if config_path.is_file():
        import yaml

        config = parse_config(yaml.safe_load(config_path.read_text()) or {})
    else:
        config = VersionGuardConfig()

    # Auto-detect conventional commits if commitlint config exists
    if config.strategy == "manifest-only":
        for name in COMMITLINT_GLOBS:
            if (project_dir / name).exists():
                config = config._replace(strategy="conventional")
                break

    return config


# -- Manifest detection --

KNOWN_MANIFESTS = [
    ManifestSpec(path="package.json", field="version"),
    ManifestSpec(path="pyproject.toml", field="project.version"),
    ManifestSpec(path="Cargo.toml", field="package.version"),
    ManifestSpec(path="composer.json", field="version"),
    ManifestSpec(path=".claude-plugin/plugin.json", field="version"),
]


def detect_manifests(project_dir: Path) -> list[ManifestSpec]:
    found: list[ManifestSpec] = []
    for spec in KNOWN_MANIFESTS:
        if (project_dir / spec.path).is_file():
            found.append(spec)
    return found


# -- Version reading --

def read_manifest_version(project_dir: Path, spec: ManifestSpec) -> str | None:
    filepath = project_dir / spec.path
    if not filepath.is_file():
        return None
    text = filepath.read_text()
    if spec.field is None:
        return text.strip() or None
    if spec.path.endswith(".toml"):
        import tomllib

        data = tomllib.loads(text)
    elif spec.path.endswith(".json"):
        data = json.loads(text)
    elif spec.path.endswith((".yaml", ".yml")):
        import yaml

        data = yaml.safe_load(text)
    else:
        return None
    val = resolve_dotted(data, spec.field)
    return str(val) if val is not None else None

def check_manifest_consistency(project_dir: Path, specs: list[ManifestSpec]) -> tuple[bool, str]:
    versions: dict[str, str] = {}
    for spec in specs:
        v = read_manifest_version(project_dir, spec)
        if v is not None:
            versions[spec.path] = v
    if len(versions) <= 1:
        return True, "Single or no manifests found."
    unique = set(versions.values())
    if len(unique) == 1:
        return True, f"All {len(versions)} manifests agree on version {unique.pop()}."
    lines = [f"  {path}: {ver}" for path, ver in sorted(versions.items())]
    return (
        False,
        "BLOCKED: Manifest versions disagree:\n" + "\n".join(lines)
        + "\n\nAll manifest files must declare the same version.",
    )


# -- Git helpers --


def get_latest_tag_version(prefix: str = "v", cwd: Path | None = None) -> semver.Version | None:
    tag = get_latest_tag(prefix, cwd)
    if tag is None:
        return None
    import semver

    raw = tag[len(prefix):] if tag.startswith(prefix) else tag
    try:
        return semver.Version.parse(raw)
    except ValueError:
        return None


# -- Conventional commits parser --

COMMIT_TYPE_RE = re.compile(r"^(\w+)(?:\([^)]*\))?(!)?\s*:")
BREAKING_FOOTER_RE = re.compile(r"^BREAKING[ -]CHANGE\s*:", re.MULTILINE)

BUMP_LEVELS = {"major": 3, "minor": 2, "patch": 1, "none": 0}

COMMIT_TYPE_BUMP: dict[str, str] = {
    "fix": "patch",
    "perf": "patch",
    "feat": "minor",
}


def _parse_bump_from_message(message: str) -> str:
    first_line = message.split("\n", 1)[0]
    match = COMMIT_TYPE_RE.match(first_line)
    if not match:
        return "none"
    commit_type = match.group(1).lower()
    has_bang = match.group(2) == "!"
    if has_bang:
        return "major"
    if BREAKING_FOOTER_RE.search(message):
        return "major"
    return COMMIT_TYPE_BUMP.get(commit_type, "none")


def compute_next_version(
    base: semver.Version, tag_prefix: str = "v", cwd: Path | None = None
) -> semver.Version:
    tag_ref = f"{tag_prefix}{base}"
    result = subprocess.run(
        ["git", "log", f"{tag_ref}..HEAD", "--format=%B---COMMIT_END---", "--max-count=500"],
        capture_output=True, text=True, cwd=cwd,
    )
    highest = "none"
    for block in result.stdout.split("---COMMIT_END---"):
        msg = block.strip()
        if not msg:
            continue
        bump = _parse_bump_from_message(msg)
        if BUMP_LEVELS[bump] > BUMP_LEVELS[highest]:
            highest = bump
    # next_version, not bump_*: after 2.0.0-rc.1 a feature still leads to 2.0.0.
    return base if highest == "none" else base.next_version(highest)


# -- Evaluation result --


class EvalResult(NamedTuple):
    allowed: bool
    message: str = ""


# -- Core evaluation --


def evaluate(
    *,
    config: VersionGuardConfig,
    project_dir: Path,
    commit_message: str,
    is_tag: bool,
    tag_version: str | None = None,
    branch: str | None = None,
) -> EvalResult:
    """Core enforcement logic. Returns evaluation result."""
    branch = branch if branch is not None else get_current_branch(project_dir)
    protected_re = re.compile(config.protected_branches)

    # Non-protected branches: exit silently
    if not is_tag and not protected_re.match(branch):
        return EvalResult(allowed=True, message="")

    # Resolve manifests (config or auto-detect)
    specs = config.manifests or detect_manifests(project_dir)

    if not specs:
        # No manifests found: nothing to enforce
        return EvalResult(allowed=True, message="")

    # --- Tag creation checks ---
    if is_tag and tag_version:
        for spec in specs:
            manifest_ver = read_manifest_version(project_dir, spec)
            if manifest_ver and manifest_ver != tag_version:
                return EvalResult(
                    allowed=False,
                    message=(
                        f"BLOCKED: Tag v{tag_version} does not match "
                        f"{spec.path} version {manifest_ver}.\n\n"
                        f"Update {spec.path} to {tag_version} before tagging, "
                        f"or use tag v{manifest_ver} instead."
                    ),
                )
        return EvalResult(allowed=True, message="")

    # --- Commit checks ---
    release_re = re.compile(config.release_pattern, re.IGNORECASE)
    is_release = bool(release_re.match(commit_message))

    # Check manifest consistency (blocks on release commits)
    if len(specs) > 1:
        ok, msg = check_manifest_consistency(project_dir, specs)
        if not ok:
            if is_release:
                return EvalResult(allowed=False, message=msg)
            # Advisory for regular commits: Claude reads this, so it must not
            # say the commit was blocked.
            advice = msg.replace("BLOCKED:", "[version-guard] WARN:", 1)
            return EvalResult(allowed=True, message=advice)

    # Read the manifest version (use first manifest as canonical)
    manifest_version_str = None
    for spec in specs:
        v = read_manifest_version(project_dir, spec)
        if v:
            manifest_version_str = v
            break

    # Get latest tag
    latest_tag = get_latest_tag_version(config.tag_prefix, project_dir)

    # No tags: advisory only, never block, and only worth saying at a release
    if latest_tag is None:
        if not is_release:
            return EvalResult(allowed=True, message="")
        return EvalResult(
            allowed=True,
            message=(
                "[version-guard] INFO: No version tags found in this repository.\n"
                f"Consider creating an initial tag (e.g., git tag -a {config.tag_prefix}0.1.0 "
                f"-m 'Initial version') to enable version tracking."
            ),
        )

    import semver

    # --- Tier 2: Conventional commits analysis (opt-in) ---
    if config.strategy == "conventional":
        computed = compute_next_version(latest_tag, config.tag_prefix, project_dir)

        if is_release and manifest_version_str:
            try:
                manifest_ver = semver.Version.parse(manifest_version_str)
            except ValueError:
                return EvalResult(
                    allowed=True,
                    message=f"[version-guard] WARN: Could not parse manifest version '{manifest_version_str}' as semver.",
                )

            # 2.0.0-rc.1 sorts below 2.0.0 but is a release on the way to it, so
            # it is high enough, unless that candidate or a later one is tagged.
            if (
                manifest_ver.finalize_version() < computed
                or manifest_ver < latest_tag
                or manifest_ver == latest_tag < computed
            ):
                return EvalResult(
                    allowed=False,
                    message=(
                        f"BLOCKED: Manifest version {manifest_ver} is too low.\n"
                        f"Commits since {config.tag_prefix}{latest_tag} require at least {computed}.\n\n"
                        f"Update your manifest(s) to {computed} or higher before releasing."
                    ),
                )

            if manifest_ver > computed:
                return EvalResult(
                    allowed=True,
                    message=(
                        f"[version-guard] WARN: Manifest version {manifest_ver} is higher "
                        f"than computed {computed}.\n"
                        f"Commits since {config.tag_prefix}{latest_tag} only justify {computed}. "
                        f"Proceeding -- ensure the higher version is intentional."
                    ),
                )

            # Exact match
            return EvalResult(allowed=True, message="")

        # Advisory for regular commits on protected branches
        if not is_release and computed > latest_tag:
            return EvalResult(
                allowed=True,
                message=(
                    f"[version-guard] INFO (advisory only -- no action needed):\n"
                    f"Commits since {config.tag_prefix}{latest_tag} suggest "
                    f"next version should be {computed}."
                ),
            )

    # --- Tier 1: Manifest-tag consistency (always on) ---
    if is_release and manifest_version_str:
        try:
            manifest_ver = semver.Version.parse(manifest_version_str)
        except ValueError:
            pass
        else:
            if manifest_ver <= latest_tag:
                return EvalResult(
                    allowed=False,
                    message=(
                        f"BLOCKED: Manifest version {manifest_ver} is not newer than "
                        f"the latest tag {config.tag_prefix}{latest_tag}.\n\n"
                        f"Bump the version in your manifest file(s) above {latest_tag} "
                        f"before releasing."
                    ),
                )

    return EvalResult(allowed=True, message="")


# -- Commands --


def check(project_dir: str | None = None, dry_run: bool = False) -> int:
    """Check version consistency for the current project."""
    pdir = Path(project_dir) if project_dir else Path.cwd()
    config = load_config(pdir)

    # For CLI check, simulate a release commit to trigger full validation
    result = evaluate(
        config=config,
        project_dir=pdir,
        commit_message="release: check",
        is_tag=False,
    )

    if result.message:
        print(result.message)

    return 1 if not result.allowed and not dry_run else 0


def hook() -> int:
    """Claude Code PreToolUse hook entry point. Reads JSON from stdin."""
    cmd, cwd, powershell = read_shell_call()

    is_commit = runs_git_command(cmd, "commit", powershell)
    is_tag_cmd = runs_git_command(cmd, "tag", powershell)

    if not is_commit and not is_tag_cmd:
        return 0

    # Resolve the repos the git command may target (payload cwd + any `cd
    # <path>` hops or `git -C <path>`), not the hook process cwd. An optional
    # hop (`cd X; git ...`) yields several; each is judged and the stricter
    # result wins.
    self_staging = is_commit and stages_at_commit_time(cmd, powershell)
    advice: list[str] = []
    for project_dir in resolve_repo_roots(cmd, cwd, "commit|tag", powershell):
        if project_dir is None:
            what = "commit" if is_commit else "tag"
            advice.append(UNREADABLE_REPO_MESSAGE.format(guard="version", what=what))
            continue
        result = _judge_repo(
            cmd,
            project_dir,
            is_commit=is_commit,
            is_tag_cmd=is_tag_cmd,
            self_staging=self_staging,
        )
        if not result.allowed:
            print(result.message, file=sys.stderr)
            return 2
        if result.message:
            advice.append(result.message)

    print_context("PreToolUse", advice)
    return 0


def _judge_repo(
    cmd: str, project_dir: Path, *, is_commit: bool, is_tag_cmd: bool, self_staging: bool
) -> EvalResult:
    """Judge `cmd` against one candidate repo."""
    config = load_config(project_dir)
    branch = get_current_branch(project_dir)

    # Block staging-at-commit-time forms (combined add+commit, -a/-am/--all),
    # but only where the guard has something to enforce: protected branches.
    if self_staging and re.match(config.protected_branches, branch):
        return EvalResult(False, STAGING_SEPARATION_MESSAGE.format(guard="version"))

    # Extract commit message for release detection.
    # Handles both -m "msg" and HEREDOC patterns (cat <<'EOF' ... EOF).
    # For release detection we only need to know if the message starts with
    # "release:" or "chore(release):" -- so search the entire command string
    # as a heuristic rather than trying to precisely parse shell quoting.
    commit_message = ""
    if is_commit:
        # Try direct -m extraction first
        msg_match = re.search(r"""-m\s+(['"])(.*?)\1""", cmd)
        if msg_match:
            commit_message = msg_match.group(2)
        elif re.search(r"release:|chore\(release\):", cmd, re.IGNORECASE):
            # HEREDOC or other format -- extract the release line
            release_match = re.search(
                r"((?:release:|chore\(release\):)\s*\S.*)", cmd, re.IGNORECASE
            )
            commit_message = release_match.group(1) if release_match else ""

    # Extract tag version for tag checks.
    # Parse the positional argument to `git tag` by finding the tag prefix
    # anywhere in the command after "git tag".
    tag_version = None
    if is_tag_cmd:
        # Find tag_prefix followed by a semver-like string. Only the characters
        # semver allows: a closing quote or a `;` is not part of the version.
        tag_match = re.search(
            re.escape(config.tag_prefix) + r"(\d+\.\d+\.\d+[0-9A-Za-z.+-]*)",
            cmd,
        )
        if tag_match:
            tag_version = tag_match.group(1)

    return evaluate(
        config=config,
        project_dir=project_dir,
        commit_message=commit_message,
        is_tag=is_tag_cmd,
        tag_version=tag_version,
        branch=branch,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    commands = parser.add_subparsers(dest="name", required=True)
    check_args = commands.add_parser("check", help=check.__doc__)
    check_args.add_argument("--project-dir", "-d", help="Project root. Defaults to cwd.")
    check_args.add_argument(
        "--dry-run", action="store_true", help="Show what would happen without blocking."
    )
    commands.add_parser("hook", help=hook.__doc__)
    args = parser.parse_args(argv)
    return check(args.project_dir, args.dry_run) if args.name == "check" else hook()


if __name__ == "__main__":
    sys.exit(main())
