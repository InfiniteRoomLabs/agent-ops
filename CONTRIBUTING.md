# Contributing

This repository holds five Claude Code plugins, each in `plugins/<name>/`. [README.md](README.md) says what each one is for.

## How to contribute

### 1. Create a new agent

1. Choose the division folder under `plugins/agency/agents/`
2. Follow the [agent rules](.claude/rules/agents.md): frontmatter, model tiers, tools, tags, body structure and file names
3. Test the agent in real scenarios
4. Submit a pull request

In Claude Code, the `new-agent` skill of this repository does steps 1 and 2 with you. It covers skills and commands too, and says which plugin they belong in.

### 2. Improve existing agents

- Add real-world examples and use cases
- Enhance code samples with modern patterns
- Update workflows based on new best practices
- Fix typos, improve clarity

### 3. Report issues

- Check if the issue already exists
- Provide clear reproduction steps
- Include context about your use case

## What makes a great agent

**Great agents have**:
- Narrow, deep specialization
- Distinct personality and voice
- Concrete code/template examples
- Measurable success metrics
- Step-by-step workflows

**Avoid**:
- Generic "helpful assistant" personality
- Vague descriptions without specifics
- No code examples or deliverables
- Overly broad scope
- Untested theoretical approaches

### Agents in the IRL chain of command

For agents in `core/` and `engineering/`:

1. **Iron Laws** -- Non-negotiable behavioral constraints. Place after the opening paragraph.
2. **Reference Material** -- Paths to relevant repos, docs, and configs.
3. **Delegation Pattern** -- Who they report to, who reports to them.
4. **Communication Style** -- Structured format for status reports.

## Working on a plugin

Load it from your working tree, so your uncommitted changes are what runs:

```bash
claude --plugin-dir plugins/repo-guards
```

Repeat the flag for more plugins, or pass the whole folder with `--plugin-dir plugins` (Claude Code 2.1.265 or later). For that session it replaces an installed plugin of the same name.

This repository does not run its own guards by default. Loading `repo-guards` this way is how you get them while you work here.

A plugin must work when only its own folder is copied, because that is how it is installed. Do not refer to files outside it, and do not depend on another plugin. Only `irl` may name the other plugins; everywhere else, describe the job instead of naming the part that does it.

Before you open a pull request:

```bash
uv run pytest
for target in . plugins/*/; do claude plugin validate --strict "$target" || break; done
```

[TESTING.md](TESTING.md) has the testing standards and shows how to fire a hook by hand.

## Pull requests

1. **Test your change** in real scenarios
2. **Add a line** under `## [Unreleased]` in `CHANGELOG.md` for anything a user would notice
3. **Submit a PR** with:
   - A clear title, such as "Add [agent name] to [division]"
   - What it does
   - How you tested it

Leave the version alone. It is set at [release time](.claude/rules/release.md).

## File encoding

**UTF-8 only.** No smart quotes, em dashes, or copy-pasted Office characters. Use ASCII equivalents.

## Git discipline

- Imperative mood commit messages
- Never rewrite shared branch history
- Never commit secrets or credentials
