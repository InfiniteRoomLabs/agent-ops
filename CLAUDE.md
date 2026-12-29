# CLAUDE.md

Guidance for Claude Code when working in this repository: the public plugin marketplace of Infinite Room Labs. `README.md` says what each plugin does and how users install it.

## The five plugins

Each lives in `plugins/<name>/` with its own manifest. `.claude-plugin/marketplace.json` lists them.

| Plugin | Holds |
|---|---|
| `core` | Cost policy, ADHD output style |
| `repo-guards` | Release guard hooks, their scripts, release skills |
| `irl` | Everything about the homelab: its facts, beads, secrets, onboarding |
| `workbench` | Optional development skills |
| `agency` | The agents, market-scan, trend-watch |

- **If it is unclear where something belongs, it does not go in `core`.** `core` is on in every session everywhere, so it stays small and contains no Python.
- Release guards go in `repo-guards` only: each repository chooses whether it wants them.
- **A plugin is installed as a copy of its own folder.** Nothing in it may name a file outside it, and no plugin depends on another.
- **Only `irl` names the other plugins or the homelab.** The other four must make sense alone, prompts included. Where one needs something another provides, its text names the job ("scan the history for secrets"), not the plugin, skill or agent; Claude finds a matching skill by its description. `tests/test_plugin_boundaries.py` checks names. It cannot check meaning: two rules that contradict each other in different plugins are a tie too.
- Each shared idea has one owner. The repository decides its changelog file, commit rules and license; a process the user runs decides its models and reviews.
- Parts that only this repository needs go in `.claude/skills/` and `.claude/rules/`, not in a plugin.

## Before you change something

- New agent, skill or command: use the `new-agent` skill. Read `.claude/rules/agents.md` before you create an agent; the rule loads by itself only when an agent file is already open.
- Versions: change them only with `uv run tools/set_version.py <version>`. Read `.claude/rules/release.md` before a release.
- Every change a user would notice gets a line under `## [Unreleased]` in `CHANGELOG.md`.
- This repository is public. Leave out private names, hosts and paths. Write plain ASCII, with ` -- ` for a dash.

## Testing

Run `uv run pytest` before committing. After changing a manifest or a hooks file, also run `claude plugin validate --strict` on `.` and on that plugin's folder. `TESTING.md` has the testing standards (S1 to S5) and the manual checks.

This repository does not run its own guards. To run them from your working tree, start Claude Code with `claude --plugin-dir plugins/repo-guards`.

## Settings for other repositories

New repositories are cut from `InfiniteRoomLabs/template-repo`. The settings block for an existing one is in `README.md` ("Enable a plugin for one repository"): it enables `core` and `repo-guards`, not `agency`. The `irl:project-onboard` skill carries its own copy, so change both. Beside it, IRL repositories enable `superpowers` and `claude-md-management` from `claude-plugins-official`, and name their `.mcp.json` servers in `enabledMcpjsonServers` instead of setting `enableAllProjectMcpServers`.

<!-- irl-beads:begin (managed; edit outside this block) -->
## Task tracking: beads (`bd`)

Work items live in beads, in database `agent_ops` on the IRL homelab Dolt service (tailnet only). Issue ids look like `agentops-a1b2`.

- Find work `bd ready`; read `bd show <id>`; start `bd update <id> --claim`; finish `bd close <id> --reason "..."`; new `bd create --title "..." --description "..." --type task|bug|feature -p 0-4`. Full reference: `bd prime --export`.
- **The issue database is private and this repository may be public.** Never add a Dolt remote or `sync.remote`, never run `bd dolt push`, never enable or commit a JSONL export.
- `bd` says access denied or cannot connect: the machine needs the tailnet and the password. Run `/initialize-project-in-irl-beads` (it repairs both) or see the `irl-beads` skill.
- Never `bd edit` (it opens an editor and hangs an agent); use `bd update <id> --title/--description/--notes`.
<!-- irl-beads:end -->
