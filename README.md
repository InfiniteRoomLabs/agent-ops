# Infinite Room Labs plugins for Claude Code

Five Claude Code plugins that Infinite Room Labs uses for its own work: a small core, repository guards, development workflows, specialist agents, and homelab tooling. Install only the ones you want. No plugin needs another, and only `irl` knows about the others.

> **Updating from 1.x?** Everything used to be in `agency`. After the update `agency` holds only the agents, and **the guard hooks stop running until you install `repo-guards`**. See [Moving from 1.x](#moving-from-1x).

## Which plugin, and where

| Plugin | What it is for | Where to enable it | Cost per session |
|---|---|---|---|
| `core` | A cost policy for choosing how, and on which model, to run work; an ADHD-friendly output style | Everywhere | about 130 tokens, plus about 180 for the policy text |
| `repo-guards` | Hooks that keep a repository releasable, and the skills to release it | In each repository that makes releases | about 385 tokens |
| `workbench` | Development workflows: goal loop, audits, diagrams, architecture models, web UI automation | Where you want them, usually for your user | about 1,200 tokens |
| `agency` | More than 150 specialist agents in 14 divisions | Only in repositories that use the agents | about 12,000 tokens |
| `irl` | Tooling for the Infinite Room Labs homelab | On machines that reach that homelab; of little use elsewhere | about 660 tokens |

The costs are Claude Code's own estimates (`claude plugin details`) for what each session carries even when you use nothing from the plugin.

## Install

In a Claude Code session (2.1.275 or later):

```
/plugin install core --marketplace InfiniteRoomLabs/agent-ops
```

On an older version, add the marketplace first:

```
/plugin marketplace add InfiniteRoomLabs/agent-ops
/plugin install core@infinite-room-labs
```

Once the marketplace is known, install the others by name, from your shell:

```bash
claude plugin install workbench@infinite-room-labs
```

The hooks in `repo-guards` and `irl` need [`uv`](https://docs.astral.sh/uv/) on your `PATH`; `core` does not. The hooks use `if` filters (Claude Code 2.1.85), their PowerShell form (2.1.147), and `onFailure` (2.1.295). Run 2.1.295 or later to get all of it.

### Enable a plugin for one repository

Commit this as `.claude/settings.json` in the repository, or merge it into the file you have:

```json
{
  "extraKnownMarketplaces": {
    "infinite-room-labs": {
      "source": { "source": "github", "repo": "InfiniteRoomLabs/agent-ops" }
    }
  },
  "enabledPlugins": {
    "core@infinite-room-labs": true,
    "repo-guards@infinite-room-labs": true
  }
}
```

If the repository's `.gitignore` ignores `.claude/`, change that line to `.claude/*` and add `!.claude/settings.json` below it. Otherwise git never sees the file.

These settings enable the plugins but do not install them. In each clone, run this once per plugin:

```bash
claude plugin install repo-guards@infinite-room-labs --scope project
```

`--scope user` instead installs a plugin once for all your projects. A cloud session does not add the marketplaces a repository lists.

If you want the agents in a few repositories only, install `agency` with `--scope project` in those. If it is installed for your user, set `"agency@infinite-room-labs": false` in `~/.claude/settings.json` and `true` in the settings of those repositories; project settings win.

## Moving from 1.x

Keep this order: the old hooks run until step 4, so no repository is without guards in between. **If auto-update is on for this marketplace, `agency` may update itself before you start. Your repositories then have no guards until you finish step 3.**

1. Refresh the marketplace: `claude plugin marketplace update infinite-room-labs`.
2. Install the plugins you want: `claude plugin install core@infinite-room-labs`, and the same for `workbench` or `irl`.
3. In each repository that relied on the guards, add `"repo-guards@infinite-room-labs": true` under `enabledPlugins` in `.claude/settings.json`, and install it there: `claude plugin install repo-guards@infinite-room-labs --scope project`. Remove the `agency@infinite-room-labs` line only where you do not use the agents.
4. Bring `agency` to 2.0. Until you do, 1.x stays installed and every guard runs twice.
   - If you use the agents, run `claude plugin update agency@infinite-room-labs --scope user`.
   - If you do not, run `claude plugin uninstall agency@infinite-room-labs`. That removes it for your user only.
   - Either way, repeat it in each clone where you installed `agency` another way: with `--scope project` if it was for the project, with `--scope local` if it was for yourself in that repository only. `claude plugin list` shows the scope.
5. Start a new session. A running one keeps the old hooks.
6. If you use the output style, change `"outputStyle": "agency:ADHD Accessibility"` to `"core:ADHD Accessibility"`. The old name falls back to the default style with no warning. Look in `~/.claude/settings.json`, and in `.claude/settings.local.json` and `.claude/settings.json` of each repository where you chose the style: `/output-style` saves it per repository, in the local file.
7. Replace the old prefix where you wrote it yourself: `CLAUDE.md` files, scripts, and permission rules.
8. If you use worktrees: a new one now starts from the remote default branch, not from your local `HEAD`. See [Worktrees](#worktrees) for the setting that brings the old behaviour back.

A part keeps its name and changes its prefix. `/new-goal-loop` still works; the full name is now `workbench:new-goal-loop`.

| Part | Prefix in 1.x | Prefix in 2.0 |
|---|---|---|
| `orchestration-cost-policy`, the `ADHD Accessibility` output style | `agency:` | `core:` |
| `release-prep`, `manual-test`, `public-readiness`, `publish-package`, and the release guard hooks | `agency:` | `repo-guards:` |
| `new-goal-loop`, `arch-sync`, `likec4-dsl`, `persona-forge`, `prompt-refiner`, `render-mermaid`, `tsdoc`, `dep-audit`, `web-ui-automation-survey`, `web-ui-automation-components` | `agency:` | `workbench:` |
| `irl-beads`, `initialize-project-in-irl-beads`, `secrets-sync`, `project-onboard`, `tmux-session-capture`, the agents `engineering:beads-backfill-analyst` and `engineering:entropy`, and the beads guard hook | `agency:` | `irl:` |
| `market-scan`, `trend-watch`, all other agents | `agency:` | `agency:` |

`new-agent` is no longer shipped; it only made sense inside this repository. The [changelog](CHANGELOG.md) lists what 2.0 removed and what to use instead.

## `core`

| Part | Purpose |
|---|---|
| `/orchestration-cost-policy` | Choose how to run a task (inline, subagents, workflow) and on which model |
| Session hook | Puts a short version of that policy into each new session |
| Output style `core:ADHD Accessibility` | Small steps, fewer decisions, visible progress. See the [guide](docs/guides/accessibility-adhd.md) |

Choose the style with `/output-style core:ADHD Accessibility`. That saves it for the current repository only, in `.claude/settings.local.json`. To have it everywhere, set it in `~/.claude/settings.json`:

```json
{
  "outputStyle": "core:ADHD Accessibility"
}
```

- **Use the full name.** Without `core:`, the setting silently gives you the default style.
- **Project settings override user settings.** If the style stays off in one repository, look for an `outputStyle` key in its `.claude/` settings.
- Restart the session after changing the setting.

To do without the cost policy, leave `core` out. It has no other switch.

## `repo-guards`

| Hook | Runs on | Enforces |
|---|---|---|
| changelog-guard | git commit / push | Commits on a protected branch include a `CHANGELOG.md` update, or one to the file you name instead |
| version-guard | git commit / tag | The version is the same in all manifests and newer than the last tag, on protected branches |
| commit-guard | git add / commit | No staged file is build output, a cache, a dependency folder, a log, or named `.env` |
| format-files | file edit | Lock files are not edited by hand; `.tf` files are formatted |
| teammate-gate | teammate goes idle | Markdown the teammate wrote has no smart quotes or other encoding artifacts |

| Skill or command | Purpose |
|---|---|
| `/release-prep` | Run a version bump, changelog, tag and release |
| `/manual-test` | Write, run or retire a manual regression test |
| `/public-readiness` | Audit a repository before making it public (leaks, license, history) |
| `/publish-package` | Publish a package to its registry |

Enable this plugin per repository. In a repository on `main` without a `CHANGELOG.md`, changelog-guard writes an example file and blocks the commit, which you do not want everywhere.

If a repository keeps its history in another file, name that file in `.version-guard.yaml` at the root of the repository:

```yaml
changelog: LOG.md
```

changelog-guard then asks for that file instead of `CHANGELOG.md`, and never creates it for you. `/release-prep` and `/manual-test` write to it too.

The guards check what Claude does. **A command you type yourself with `!` is not checked.**

The git guards cover the Bash and the PowerShell tool. They start for a command that mentions `git`, and for one Claude Code cannot fully read, such as a command with `$(...)`; other calls start no process. Input a guard cannot read never blocks you.

They read the text of the command, so they catch mistakes and are not a security boundary. They do not see a command that another program runs (`bash -c "..."`, `cmd /c`, `Start-Process`), `git.exe`, a quoted subcommand (`git "commit"`), or a repository named by `GIT_DIR`, and they judge `(cd <dir> && git commit)` in the session's own directory. When the directory after `cd` or `git -C` cannot be read from the command, as in `cd "$(some-command)"`, they allow the command and tell Claude that it was not checked. That also holds for a commit after such a `cd` in a loop or behind a condition, even if the `cd` never ran.

commit-guard looks at file names only, so it is not a secret scanner: `.env.local` and key files pass.

teammate-gate also sends a teammate back for old characters in a file it only touched. To turn it off, put this at the top of the repository's `CLAUDE.md`:

```yaml
---
enforcement:
  teammate_validation: false
---
```

version-guard finds common manifests by itself. For more than one version file or another tag prefix, add a `.version-guard.yaml`; [this repository's own](.version-guard.yaml) is an example.

## `workbench`

| Skill or command | Purpose |
|---|---|
| `/new-goal-loop` | Set up a repository to build phase by phase toward a `GOAL.md` |
| `/arch-sync` | Reconcile the LikeC4 model with the code |
| `/likec4-dsl` | LikeC4 DSL and CLI reference |
| `/dep-audit` | Audit dependencies for license, security and staleness |
| `/persona-forge` | Generate and refine a purpose-built persona for a task |
| `/prompt-refiner` | Restructure a vague prompt into clear instructions |
| `/render-mermaid` | Render a Mermaid diagram to an image or PDF |
| `/tsdoc` | Write or fix TypeScript doc comments (TSDoc) |
| `/web-ui-automation-survey` | Map a live web app, read-only, into an automation report |
| `/web-ui-automation-components` | Turn that report into typed Puppeteer components and page objects |

| Workflow | Purpose |
|---|---|
| `review-gate` | Experimental: the review gate of `/new-goal-loop` as a [dynamic workflow](https://code.claude.com/docs/en/workflows.md), run as `/workbench:review-gate`. The skill says how to try it |

For general engineering workflows (architecture decisions, debugging, incident response, testing strategy), use Anthropic's `engineering` plugin: `claude plugin install engineering --marketplace anthropics/knowledge-work-plugins` (Claude Code 2.1.292 or later). For code review, use the built-in `/code-review`.

## `irl`

| Skill or command | Purpose |
|---|---|
| `/irl-beads`, `/initialize-project-in-irl-beads` | Set up, repair and backfill beads issue tracking on the homelab |
| `/irl-stack` | What runs on the homelab and where: namespace, dashboards, services, secrets flow, domains |
| `/project-onboard` | Set up a repository with Infinite Room Labs conventions, using the other plugins |
| `/secrets-sync` | Sync secrets from Bitwarden to Ansible Vault and Kubernetes |
| `/tmux-session-capture` | Recover terminal context from tmux pane history |
| Agent `engineering:beads-backfill-analyst` | Turns repository history into candidate issues; `/irl-beads` starts it |
| Agent `engineering:entropy` | Syncs secrets and watches their age; `/secrets-sync` starts it |

A hook guards the private issue database: `bd` commands that would push or export it into a repository are blocked, in Bash and in PowerShell. It too reads only the text of the command. The database is private, so it is stricter than the git guards: it blocks the command when it cannot run or cannot read its input, and it treats a directory it cannot read from the command as the project.

**Temporary: a dispatch log.** A second hook counts how often an agent is started without a `model`. For each call of the Agent tool it appends the date, the agent type and whether `model` was set to `dispatch-log.jsonl` in the plugin's data directory on your machine, and nothing else: no prompt, description, path or session id. It runs in the background and cannot block a call. After about a week of use the counts decide whether a hook should ask for `model`; then the log is removed. Print them from a clone of this repository:

```bash
uv run plugins/irl/scripts/dispatch_log.py summary
```

On Windows the counts can be a little low: agents started at the same moment can overwrite each other's lines.

## `agency`

To hand one task to a specialist, type `@` and pick the agent from the list, or ask for it by name. To run a whole session as one agent, start Claude Code with it from your shell:

```bash
claude --agent agency:testing:test-strategist
```

Such a session has that agent's system prompt in place of the default one, and only the tools the agent lists.

`/market-scan` analyzes a market segment and its competitors. `/trend-watch` is a quick trend check for a technology or a market.

An agent's full name is `agency:<division>:<name>`:

| Division | Agents |
|---|---|
| `core` | `ceo`, `reality-checker` |
| `design` | `brand-guardian`, `image-prompt-engineer`, `inclusive-visuals-specialist`, `ui-designer`, `ux-architect`, `ux-researcher`, `visual-storyteller`, `whimsy-injector` |
| `engineering` | `ai-cost-optimizer`, `ai-engineer`, `backend-architect`, `cicd-engineer`, `cicd-intern`, `code-reviewer`, `cto`, `data-engineer`, `database-optimizer`, `debugger`, `devops-manager`, `embedded-firmware-engineer`, `feishu-integration-developer`, `frontend-developer`, `git-workflow-master`, `incident-response-commander`, `infra-engineer`, `infra-intern`, `integration-engineer`, `mobile-app-builder`, `oss-health-checker`, `platform-engineer`, `rapid-prototyper`, `security-lead`, `senior-developer`, `solidity-smart-contract-engineer`, `technical-writer`, `threat-detection-engineer`, `vp-engineering`, `wechat-mini-program-developer` |
| `game-development` | `audio-engineer`, `designer`, `godot-gameplay-scripter`, `godot-multiplayer-engineer`, `godot-shader-developer`, `level-designer`, `narrative-designer`, `roblox-avatar-creator`, `roblox-experience-designer`, `roblox-systems-scripter`, `technical-artist`, `unity-architect`, `unity-editor-tool-developer`, `unity-multiplayer-engineer`, `unity-shader-graph-artist`, `unreal-multiplayer-architect`, `unreal-systems-engineer`, `unreal-technical-artist`, `unreal-world-builder` |
| `marketing` | `app-store-optimizer`, `baidu-seo-specialist`, `bilibili-content-strategist`, `book-co-author`, `carousel-growth-engine`, `china-ecommerce-operator`, `content-creator`, `cross-border-ecommerce`, `douyin-strategist`, `growth-hacker`, `instagram-curator`, `kuaishou-strategist`, `linkedin-content-creator`, `livestream-commerce-coach`, `podcast-strategist`, `private-domain-operator`, `reddit-community-builder`, `seo-specialist`, `short-video-editing-coach`, `social-media-strategist`, `tiktok-strategist`, `twitter-engager`, `wechat-official-account`, `weibo-strategist`, `xiaohongshu-specialist`, `zhihu-strategist` |
| `paid-media` | `auditor`, `creative-strategist`, `paid-social-strategist`, `ppc-strategist`, `programmatic-buyer`, `search-query-analyst`, `tracking-specialist` |
| `product` | `behavioral-nudge-engine`, `feedback-synthesizer`, `requirements-engineer`, `sprint-prioritizer` |
| `project-management` | `experiment-tracker`, `jira-workflow-steward`, `project-shepherd`, `retro-facilitator`, `studio-operations`, `studio-producer`, `workflow-optimizer` |
| `research` | `calm-company-underwriter`, `competitor-scanner`, `lead-finder`, `tech-evaluator` |
| `sales` | `account-strategist`, `coach`, `deal-strategist`, `discovery-coach`, `engineer`, `outbound-strategist`, `pipeline-analyst`, `proposal-strategist` |
| `spatial-computing` | `macos-spatial-metal-engineer`, `terminal-integration-specialist`, `visionos-spatial-engineer`, `xr-cockpit-interaction-specialist`, `xr-immersive-developer`, `xr-interface-architect` |
| `specialized` | `agentic-identity-trust`, `blockchain-security-auditor`, `compliance-auditor`, `corporate-training-designer`, `cultural-intelligence-strategist`, `data-consolidation-agent`, `developer-advocate`, `document-generator`, `government-digital-presales-consultant`, `healthcare-marketing-compliance`, `identity-graph-operator`, `lsp-index-engineer`, `mcp-builder`, `model-qa`, `recruitment-specialist`, `report-distribution-agent`, `sales-data-extraction-agent`, `study-abroad-advisor`, `supply-chain-strategist`, `zk-steward` |
| `support` | `accounts-payable-agent`, `analytics-reporter`, `executive-summary-generator`, `financial-controller`, `legal-compliance-checker`, `support-responder` |
| `testing` | `accessibility-auditor`, `api-tester`, `evidence-collector`, `performance-benchmarker`, `qa-triage-lead`, `test-results-analyzer`, `test-strategist` |

## Worktrees

No plugin here adds worktree hooks; Claude Code's own git worktrees apply. Add `.claude/worktrees/` to your `.gitignore`. A new worktree starts from the remote default branch; to start it from your local `HEAD`, set `"worktree": {"baseRef": "head"}` in `.claude/settings.json`.

## Contributing and testing

`workbench` and `agency` ship eval cases in their `evals/` folders, which check that a request reaches the right skill or agent, or none. From a clone, run a plugin's cases with `claude plugin eval plugins/workbench` or `claude plugin eval plugins/agency` (Claude Code 2.1.269 or later). **A run makes model calls on your account**, three runs with the plugin and three without for each case by default; `--runs 1 --ablation none` runs each once.

See [CONTRIBUTING.md](CONTRIBUTING.md) for how to change a plugin and load it from a clone, and [TESTING.md](TESTING.md) for the test suite, which also runs in CI.

## Origins

The agents merge two sources:
- **IRL agent-ops** (v0.2.x): Governance infrastructure, Iron Laws, DevOps org chart
- **Agency Agents** (MIT): 142+ battle-tested agent personalities across 12 business divisions

## License

MIT. See [LICENSE](LICENSE). Agent personalities are derived from the upstream
Agency Agents project, also MIT-licensed (see Origins above).
