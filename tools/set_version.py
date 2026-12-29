# /// script
# dependencies = ["semver>=3.1.3"]
# ///
"""Write one version into every plugin manifest; the plugins share a version.

  uv run tools/set_version.py 2.1.0
  uv run tools/set_version.py 2.1.0-rc.1

The manifests are those of the plugins .claude-plugin/marketplace.json lists.
CHANGELOG.md, the commit and the tags stay manual: .claude/rules/release.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import semver

ROOT = Path(__file__).resolve().parent.parent


def manifests(root: Path = ROOT) -> list[Path]:
    """The plugin.json of every plugin in the marketplace file."""
    marketplace = json.loads(
        (root / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8")
    )
    return [root / p["source"] / ".claude-plugin" / "plugin.json" for p in marketplace["plugins"]]


def _semver(text: str) -> str:
    if not semver.Version.is_valid(text):
        raise argparse.ArgumentTypeError(
            f"{text!r} is not a semantic version such as 2.1.0 or 2.1.0-rc.1"
        )
    return text


def main(argv: list[str] | None = None, *, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("version", type=_semver, help="the new version, without a leading v")
    version = parser.parse_args(argv).version

    # Read them all before writing any, so a broken manifest changes nothing.
    loaded = [(path, json.loads(path.read_text(encoding="utf-8"))) for path in manifests(root)]
    for path, data in loaded:
        print(f"{data['name']}: {data.get('version')} -> {version}")
        data["version"] = version
        text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
        path.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
