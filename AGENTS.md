# AGENTS.md -- agent-ops (for Codex)

Read `~/.codex/AGENTS.md` (global) and `./CLAUDE.md` (this repo) first. `CLAUDE.md`
is the authoritative brief and applies to you too.

## What this repo is

The Claude Code marketplace for Infinite Room Labs (open source, MIT) and the
**source of truth** for every agent, skill, command, and hook the org uses. If
you are creating, modifying, or reasoning about agent tooling anywhere on this
machine, start here.

- `plugins/<name>/` -- the five plugins, each with its own `.claude-plugin/plugin.json`,
  and `skills/`, `commands/`, `agents/`, `hooks/` and `scripts/` as needed.
- `CLAUDE.md` -- which plugin holds what, and the rules for all of them.

Claude Code loads the next three files by itself when they apply. Codex does not, so
read them yourself:

- `.claude/rules/agents.md` -- before you create or change an agent (frontmatter, model
  tiers, tools, tags).
- `.claude/rules/release.md` -- before you touch a version, a manifest or `CHANGELOG.md`.
- `.claude/skills/new-agent/SKILL.md` -- before you add an agent, skill or command.

## Codex notes

- This is a Claude Code marketplace; components are authored for Claude Code's
  agent/skill/command/hook model. When porting a pattern to Codex, translate the
  mechanism (e.g. Claude Code hooks -> Codex equivalents) rather than copying
  verbatim.
- A planned cross-platform feature will keep CLAUDE.md and AGENTS.md (and Codex
  support generally) in sync across the marketplace. Until it lands, keep this
  file and `CLAUDE.md` consistent by hand.

Keep this AGENTS.md and `CLAUDE.md` in sync: change a convention in one, change it
in both.

<!-- irl-beads:begin (managed; edit outside this block) -->
## Task tracking: beads (`bd`)

Work items live in beads, in database `agent_ops` on the IRL homelab Dolt service (tailnet only). Issue ids look like `agentops-a1b2`.

- Find work `bd ready`; read `bd show <id>`; start `bd update <id> --claim`; finish `bd close <id> --reason "..."`; new `bd create --title "..." --description "..." --type task|bug|feature -p 0-4`. Full reference: `bd prime --export`.
- **The issue database is private and this repository may be public.** Never add a Dolt remote or `sync.remote`, never run `bd dolt push`, never enable or commit a JSONL export.
- `bd` says access denied or cannot connect: the machine needs the tailnet and the password. Run `/initialize-project-in-irl-beads` (it repairs both) or see the `irl-beads` skill.
- Never `bd edit` (it opens an editor and hangs an agent); use `bd update <id> --title/--description/--notes`.
<!-- irl-beads:end -->
