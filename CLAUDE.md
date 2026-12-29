# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What This Is

Infinite Room Labs AI Agency -- a single Claude Code plugin providing 156+ specialized agents with NEXUS multi-agent orchestration. It is the company's open-source toolkit for running the business through AI agent teams.

## Repository Structure

Single plugin: `infinite-room-labs@agency`. All components live at the repo root.

```
.claude-plugin/plugin.json        # plugin manifest with agent directory declarations
agents/                            # 156+ agent definitions organized by division
  core/                            # CEO, Orchestrator, Reality Checker
  engineering/                     # CTO, VP Eng, DevOps chain, Entropy (secrets) + imported specialists
  design/                          # UI, UX, brand, visual specialists
  marketing/                       # Growth, content, social media, SEO specialists
  sales/                           # Account strategy, pipeline, outbound specialists
  paid-media/                      # PPC, programmatic, social ads specialists
  product/                         # Sprint planning, feedback, behavioral design
  project-management/              # Studio production, project shepherding, experiments
  testing/                         # Evidence collection, benchmarking, API testing
  support/                         # Analytics, finance, infrastructure, legal, support
  research/                        # Competitive intelligence, tech evaluation
  spatial-computing/               # XR, visionOS, Metal, immersive specialists
  game-development/                # Unity, Unreal, Godot, Roblox, narrative design
  specialized/                     # Cross-cutting: compliance, blockchain, data, MCP
skills/                            # 34 user-invocable workflows
  nexus/                           # Full multi-agent orchestration (replaces devops-team)
  nexus-sprint/                    # 2-6 week feature/MVP builds
  nexus-micro/                     # 1-5 day tasks with pre-built runbooks
  load-agent/                      # SUMMON agent persona loading
  end-agent-session/               # SUMMON session teardown
  new-agent/                       # Agent scaffolding
  project-onboard/                 # Repository onboarding
  prompt-refiner/                  # Prompt improvement workflow
  release-prep/                    # Release cycle management
  dep-audit/                       # Dependency auditing
  market-scan/                     # Market research
  irl-beads/                       # beads (bd) on the homelab Dolt service: setup, repair, backfill
  web-ui-automation-survey/        # Read-only live-app survey -> automation report
  web-ui-automation-components/    # Survey report -> typed Puppeteer components
  architecture/ code-review/ debug/ deploy-checklist/ documentation/
  incident-response/ standup/ system-design/ tech-debt/ testing-strategy/
                                   # Engineering pack (vendored from Anthropic's
                                   # `engineering` Cowork plugin v1.2.0; links to
                                   # CONNECTORS.md at repo root)
commands/                          # 7 slash commands
  find-agent.md                    # Tag-based agent/skill/command search
  load-agent.md                    # Agent loading command
  end-agent-session.md             # Session cleanup
  publish-package.md               # Package publishing workflow
  trend-watch.md                   # Trend monitoring
  initialize-project-in-irl-beads.md  # Script-run beads setup on the homelab Dolt service
hooks/hooks.json                   # SessionStart, PreCompact, PreToolUse hooks
scripts/
  summon.py                        # Agent discovery & session state CLI
  changelog-guard.py               # Commit protection for CHANGELOG
  irl_beads.py                     # beads setup/verify/login + guard and SessionStart hooks (stdlib only)
  irl_beads_history.py             # history digest -> chunks, candidates -> `bd import`
strategy/                          # NEXUS reference material
  nexus-strategy.md                # Full orchestration doctrine
  playbooks/                       # Phase 0-6 playbooks
  coordination/                    # Handoff templates, activation prompts
  runbooks/                        # Scenario-specific execution guides
registry.yaml                     # Master index of all components
```

## Agent Frontmatter Schema

All agents use this extended frontmatter:

```yaml
---
description: {string}              # Required: trigger text for Claude Code agent selection
model: {opus|sonnet|haiku}         # Required: model tier
tools: {comma-separated list}      # Required: tool access
color: {hex or color name}         # Required: visual indicator
tags:
  function: [{enum list}]          # engineering, operations, finance, research, executive, revenue, creative
  scenario: [{kebab-case list}]    # workflow contexts
  custom: [{kebab-case list}]      # freeform labels
---
```

## Model Tiers

| Tier | Use Case | Agents |
|------|----------|--------|
| opus | Executives, orchestrators, final quality gates | CEO, CTO, VP Eng, Orchestrator, Reality Checker |
| sonnet | Mid-level specialists (default for most agents) | Engineers, designers, marketers, analysts |
| haiku | Simple tasks, research, validation | Interns, basic lookups |

## NEXUS Orchestration

NEXUS replaces the old `/devops-team` skill with universal multi-agent orchestration:

| Mode | Skill | Agents | Timeline | Use Case |
|------|-------|--------|----------|----------|
| Full | `/nexus` | All | 12-24 weeks | Complete product lifecycle |
| Sprint | `/nexus-sprint` | 15-25 | 2-6 weeks | Feature/MVP builds |
| Micro | `/nexus-micro` | 5-10 | 1-5 days | Specific tasks (bug fix, campaign, audit) |

## Tagging Convention

**Standard function values**: engineering, operations, finance, research, executive, revenue, creative

**Scenario and custom tags**: freeform, use kebab-case

## Adding Components

Use the `new-agent` skill, or manually:

1. Create the file in the correct division directory under `agents/`
2. Include YAML frontmatter with `description`, `model`, `tools`, `color`, and `tags`
3. Update `registry.yaml` at the repo root
4. If adding a new division, update the `agents` array in `.claude-plugin/plugin.json`

## Notable Engineering Agents

**Entropy** (`agents/engineering/entropy.md`) -- Secrets lifecycle manager. Tracks rotation schedules, reports overdue secrets, and coordinates with `bw-sync.sh` for Bitwarden-to-Ansible/K8s sync. Invoke when auditing secret age, planning a rotation sprint, or responding to a compromised credential. Tags: `engineering`, `secrets`, `compliance`.

## Testing

Run `uv run pytest` before committing. Testing conventions, the five testing standards
(S1-S5), and the not-yet-automated manual checks live in **`TESTING.md`**. Standard S1
(every top-level `scripts/*.py` has its `tests/test_<name>.py`) is a test in the suite.
`tests/test_hooks_config.py` checks `hooks/hooks.json`. The guards run while you work here
only if the plugin is loaded: start Claude Code with `claude --plugin-dir .` to run the
working-tree version (see `CONTRIBUTING.md`).

## Release Workflow

This repo tracks three independent versions:

| File | Version | Bumped when |
|------|---------|-------------|
| `.claude-plugin/plugin.json` | plugin version | any change a plugin user would care about |
| `pyproject.toml` | (synced to plugin.json) | every plugin bump -- the version-guard hook will block the commit if these disagree |
| `.claude-plugin/marketplace.json` (agency entry) | marketplace catalog version | independent; bump when the marketplace listing itself needs to change |

**Always use `tools/version_bump.py` to bump versions.** Do not edit the three files by hand -- the script handles plugin/pyproject sync, marketplace independence, and `uv lock` refresh in one step.

```bash
# Most common: same bump across plugin + pyproject (synced pair)
uv run tools/version_bump.py --plugin minor --pyproject minor

# Bump everything together (plugin + pyproject + marketplace entry)
uv run tools/version_bump.py --all minor

# Marketplace entry alone (catalog metadata change, no plugin behavior change)
uv run tools/version_bump.py --marketplace patch

# Pin to an exact version
uv run tools/version_bump.py --plugin set:2.0.0 --pyproject set:2.0.0

# Preview without writing
uv run tools/version_bump.py --all minor --dry-run
```

Bump-level guidance (Semantic Versioning):

- `major` -- breaking change to a plugin component contract (renamed agent, removed skill, hook signature change)
- `minor` -- new agent/skill/command/hook/output style, additive behavior
- `patch` -- bug fix, doc fix, internal refactor with no consumer-visible change

After bumping: edit `CHANGELOG.md` by hand, add a `## [agency-<new-version>] - YYYY-MM-DD` section above the previous one, then `git add` and commit. The script does not touch CHANGELOG, the staging area, or git history.

## Installation

```bash
# Install the agency plugin (Claude Code 2.1.275 or later)
/plugin install agency --marketplace InfiniteRoomLabs/agent-ops

# Older versions: add the marketplace first
/plugin marketplace add InfiniteRoomLabs/agent-ops
/plugin install agency@infinite-room-labs
```

## Cross-Repo Integration

New repos are cut from `InfiniteRoomLabs/template-repo`, which already carries this file. For an existing repo, `.claude/settings.json` (committed via the `.gitignore` allowlist `.claude/*`, `!.claude/.gitignore`, `!.claude/settings.json`) is:

```json
{
  "extraKnownMarketplaces": {
    "claude-plugins-official": {
      "source": { "source": "github", "repo": "anthropics/claude-plugins-official" }
    },
    "infinite-room-labs": {
      "source": { "source": "github", "repo": "InfiniteRoomLabs/agent-ops" }
    }
  },
  "enabledPlugins": {
    "agency@infinite-room-labs": true,
    "superpowers@claude-plugins-official": true,
    "claude-md-management@claude-plugins-official": true
  },
  "enabledMcpjsonServers": ["likec4"]
}
```

These settings enable the plugins but do not install them. In each clone, run `claude plugin install <plugin>@<marketplace> --scope project` once per plugin (for example `agency@infinite-room-labs`), or use `--scope user` once to cover every project. A cloud session does not add the marketplaces a repository lists.

This is the canonical default plugin set. `agency` is the only plugin this marketplace ships (`core@infinite-room-labs` never existed); `superpowers` comes from the official marketplace (obra's `superpowers-marketplace` is superseded). `enabledMcpjsonServers` names the project `.mcp.json` servers a fresh clone may start without a prompt; prefer it over `enableAllProjectMcpServers`.

<!-- irl-beads:begin (managed; edit outside this block) -->
## Task tracking: beads (`bd`)

Work items live in beads, in database `agent_ops` on the IRL homelab Dolt service (tailnet only). Issue ids look like `agentops-a1b2`.

- Find work `bd ready`; read `bd show <id>`; start `bd update <id> --claim`; finish `bd close <id> --reason "..."`; new `bd create --title "..." --description "..." --type task|bug|feature -p 0-4`. Full reference: `bd prime --export`.
- **The issue database is private and this repository may be public.** Never add a Dolt remote or `sync.remote`, never run `bd dolt push`, never enable or commit a JSONL export.
- `bd` says access denied or cannot connect: the machine needs the tailnet and the password. Run `/initialize-project-in-irl-beads` (it repairs both) or see the `irl-beads` skill.
- Never `bd edit` (it opens an editor and hangs an agent); use `bd update <id> --title/--description/--notes`.
<!-- irl-beads:end -->
