---
paths:
  - "plugins/*/agents/**"
---

# Agents

An agent is `plugins/agency/agents/<division>/<name>.md`, and its full name is `agency:<division>:<name>`. To add a division, add the folder; nothing else registers it. Every description costs tokens in each session, so no other plugin ships agents. The two exceptions are in `irl`, because they only work with the homelab: the backfill analyst and Entropy.

An agent in `agency` knows nothing about the homelab or about another plugin. It reads namespaces, addresses and services from the repository's `CLAUDE.md` and docs, or from its brief, and its commands use placeholders such as `<namespace>`. Facts about the homelab go in the `irl:irl-stack` skill.

After adding, renaming or removing an agent, update the table in `README.md`. A test compares the two.

## Frontmatter

All five keys are required.

```yaml
---
description: {when Claude Code should pick this agent}
model: {opus|sonnet|haiku}
tools: {comma-separated list}
color: {hex or color name}
tags:
  function: [{engineering|operations|finance|research|executive|revenue|creative}]
  scenario: [{workflow contexts, kebab-case, free}]
  custom: [{labels, kebab-case, free}]
---
```

## Model tiers

| Tier | Use for | Examples |
|---|---|---|
| opus | Executives and final quality gates | CEO, CTO, VP Engineering, Reality Checker |
| sonnet | Specialists (the default) | Engineers, designers, marketers, analysts |
| haiku | Simple tasks, research, validation | Interns, basic lookups |

## Tools

List only what the job needs. `tests/test_agent_frontmatter.py` holds the allowed names; an agent cannot use any other.

| Kind of agent | Tools |
|---|---|
| Reviewer or tester | Read, Grep, Glob, Bash, Skill, SendMessage |
| Writes code or files | Glob, Grep, Read, Write, Edit, Bash |
| Research, marketing, sales | Glob, Grep, Read, WebSearch, WebFetch |
| Advice only (coaches) | Read, WebSearch, WebFetch |

## Body

- First who the agent is: role, communication style, hard rules (called Iron Laws in `core/` and `engineering/`).
- Then what it does: responsibilities, step-by-step workflow, concrete deliverables with examples, measurable success criteria.
- An agent keeps no memory between runs. Do not claim that it does.
- File names are kebab-case without the division. Agents for a game engine start with its name: `unity-architect.md`.
