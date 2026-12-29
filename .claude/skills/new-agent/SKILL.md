---
name: new-agent
description: Use when creating a new agent, skill, or command in the agent-ops marketplace
allowed-tools: Read, Write, Edit, Glob, Grep
tags:
  function: [engineering, operations, finance, research]
  scenario: [agent-development]
  custom: [scaffolding, templates]
---

# Create a new agent, skill, or command

## 1. Choose the plugin

| Plugin | Takes |
|---|---|
| `agency` | Every new agent that works in any repository, and skills that only make sense beside the agents |
| `workbench` | A development workflow that is useful in many repositories. The default for a skill or command |
| `repo-guards` | Hooks and skills for releasing a repository safely |
| `irl` | Anything that needs or describes the Infinite Room Labs homelab, and anything that has to name the other plugins |
| `core` | Nothing, unless the owner says so. It is on in every session everywhere, and it contains no Python |

If it is unclear where something belongs, it does not go in `core`. A part only this repository needs goes in `.claude/skills/`, not in a plugin.

## 2. Ask for what is missing

- Type (agent, skill or command), a kebab-case name, and one sentence on when to use it.
- For an agent: the division. Existing ones are the folders in `plugins/agency/agents/`.
- Tags: `function` (engineering, operations, finance, research, executive, revenue, creative), `scenario` and `custom` (both free, kebab-case).

Search the names and descriptions in `plugins/` first. If something close exists, propose changing that instead.

## 3. Write the file

**Agent:** `plugins/agency/agents/{division}/{name}.md`. Read `.claude/rules/agents.md` first: it has the model tiers, the tools each kind of agent needs, and the body structure.

```markdown
---
description: {when Claude Code should pick this agent}
model: {opus|sonnet|haiku}
tools: {comma-separated list}
color: {hex or color name}
tags:
  function: [{functions}]
  scenario: [{scenarios}]
  custom: [{custom}]
---

# {Title}

{System prompt}
```

**Skill:** `plugins/{plugin}/skills/{name}/SKILL.md`. **Command:** `plugins/{plugin}/commands/{name}.md`.

```markdown
---
name: {name}
description: {what it does and when to use it, with the words a user would say}
tags:
  function: [{functions}]
  scenario: [{scenarios}]
  custom: [{custom}]
---

{Instructions}
```

- Add `disable-model-invocation: true` if it publishes, deletes, pushes or writes to a live system.
- Add `allowed-tools` only for commands that are safe without a prompt, each spelled out: never bare `Bash`, `uv run *` or `git diff *`.
- Write the path of a plugin file as `"${CLAUDE_PLUGIN_ROOT}/..."`, in quotes.
- A plugin is installed as a copy of its own folder. Name no file outside it.
- Outside `irl`, name no other plugin, and none of its skills or agents. Write what has to be done ("scan the history for secrets"), completely enough to do it without any other plugin. If a skill could help, say "if the session has a skill for this, use it".
- Search the other plugins for the same idea. If one already has a rule for it (which license, which model, when to ask), do not write a second one that differs.
- A Python script goes in the plugin's `scripts/` with its dependencies in a PEP 723 header, and needs `tests/test_{name}.py`.

## 4. Finish

1. Add it to that plugin's section in `README.md`; a test compares the two.
2. Add a line under `## [Unreleased]` in `CHANGELOG.md`.
3. Run `uv run pytest` and `claude plugin validate --strict plugins/{plugin}`.
4. Try it: `claude --plugin-dir plugins/{plugin}`.
