# Changelog

All notable changes to the agent-ops marketplace will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

Version 2.0.0, now a release candidate. One plugin became five, and what Claude Code has since learned to do itself is gone.

### Upgrading from 1.x

**After the update, the guard hooks do not run until you install `repo-guards`.** `agency` keeps only the agents, `market-scan` and `trend-watch`.

Keep this order, so that no repository is without guards in between. If auto-update is on for this marketplace, `agency` may update itself before you start; your repositories then have no guards until you finish step 2.

1. Refresh the marketplace (`claude plugin marketplace update infinite-room-labs`), then install what you want: `claude plugin install core@infinite-room-labs`, and the same for `workbench` or `irl`.
2. In each repository that relied on the guards, add `"repo-guards@infinite-room-labs": true` under `enabledPlugins` in `.claude/settings.json`, and run `claude plugin install repo-guards@infinite-room-labs --scope project` there. Remove the `agency` line only where you do not use the agents.
3. Update `agency`: `claude plugin update agency@infinite-room-labs --scope user`, and with `--scope project` or `--scope local` in each clone where you installed it that way. Until then 1.x stays installed and every guard runs twice. If you do not use the agents, run `claude plugin uninstall agency@infinite-room-labs` instead, with the same scopes; without `--scope` it acts on your user only. The agents cost about 12,000 tokens in every session. Then start a new session.
4. Change `"outputStyle": "agency:ADHD Accessibility"` to `"core:ADHD Accessibility"`. The old name silently gives you the default style. It may be in `~/.claude/settings.json` and in the `.claude/` settings of several repositories.
5. Replace the old prefix in your own `CLAUDE.md` files, scripts and permission rules. The README has the full table.
6. If you use worktrees, set `"worktree": {"baseRef": "head"}` in `.claude/settings.json` to keep starting them from your local `HEAD`, and add `.claude/worktrees/` to `.gitignore`. Claude Code's own worktrees start from the remote default branch. `new-goal-loop` and `project-onboard` now write the setting.
7. Repositories set up by `new-goal-loop` keep the old text until you update it.
8. You can delete leftover `settings-snapshot-*.json` files in `~/.claude/projects/<project>/memory/audit/`. Only the config tamper guard used them.

### Breaking: five plugins instead of one

- A part keeps its name and changes its prefix:
  - `core:` has `orchestration-cost-policy`, the session hook that adds the policy, and the ADHD output style.
  - `repo-guards:` has the changelog, version, commit, format and teammate guards, `release-prep`, `manual-test`, `public-readiness` and `publish-package`.
  - `workbench:` has `new-goal-loop`, `arch-sync`, `likec4-dsl`, `persona-forge`, `prompt-refiner`, `render-mermaid`, `tsdoc`, `dep-audit` and the two web UI automation skills.
  - `irl:` has `irl-beads`, `initialize-project-in-irl-beads`, `secrets-sync`, `project-onboard`, `tmux-session-capture`, the beads hooks and the agents `irl:engineering:beads-backfill-analyst` and `irl:engineering:entropy`.
  - `agency:` keeps every other agent under its old name.
- No plugin installs or needs another. `core`, `repo-guards`, `workbench` and `agency` do not name each other or the homelab; only `irl` does.
- **The agents in `agency` no longer know the Infinite Room Labs homelab.** The debugger, incident response, integration, database and platform agents read the namespace, addresses, services and domains from the repository's `CLAUDE.md` and docs. The facts are in a new skill, `irl:irl-stack`.
- `project-onboard` and the documented settings enable `core` and `repo-guards` in a repository, not `agency`.
- `new-agent` is no longer shipped. It only made sense inside this repository, where it is now a project skill.
- The five plugins share one version, and each gets its own tag, such as `core--v2.0.0`. Changelog headings no longer have the `agency-` prefix.

### Breaking: removed parts

Claude Code now does most of this itself. Use instead:

  | Removed | Use instead |
  |---|---|
  | Worktree hooks (`WorktreeCreate`, `WorktreeRemove`, `SubagentStop`) | Claude Code's git worktrees; see step 6 above |
  | `/load-agent`, `/end-agent-session`, their post-compaction checks | `claude --agent agency:<division>:<name>`; there is no switching in mid-session |
  | `/find-agent`, `registry.yaml` | The `@` list for agents, `/skills` for skills |
  | Config tamper guard | Claude Code's protected paths. It does not cover `bypassPermissions` mode or a script that writes a settings file |
  | Crash audit log and elicitation gate | No replacement |
  | `/architecture`, `/debug`, `/deploy-checklist`, `/documentation`, `/incident-response`, `/standup`, `/system-design`, `/tech-debt`, `/testing-strategy` | Anthropic's `engineering` plugin: `claude plugin install engineering --marketplace anthropics/knowledge-work-plugins` (Claude Code 2.1.292 or later) |
  | `/code-review` | The built-in `/code-review`, or the `engineering` plugin |
  | NEXUS: `/nexus`, `/nexus-sprint`, `/nexus-micro`, `strategy/`, the `orchestrator` agent | See the next table |

  | NEXUS runbook | Use instead |
  |---|---|
  | Market research sprint | `/deep-research` |
  | Bug-fix checks | `/code-review` |
  | Large parallel builds | `/batch` |
  | Security audit of a branch | `/security-review` |
  | Security audit of a whole repository | Anthropic's `claude-security` plugin: `/plugin install claude-security@claude-plugins-official` |
  | Marketing campaign, performance investigation, UX improvement | No replacement |

- **Protections that end.** MCP requests that match `mcp.block_patterns` are no longer declined or logged. Nothing blocks removing hooks or `permissions.deny` rules, or turning on `disableAllHooks`. The options these scripts read in `CLAUDE.md` frontmatter are now ignored: `mcp.block_patterns`, `mcp.audit_elicitations`, `enforcement.protected_settings`, `enforcement.blocked_settings`, `audit.stop_failures` and `audit.log_path`.

### Breaking: skills, agents and guards that behave differently

- **`publish-package`, `release-prep`, `secrets-sync` and `project-onboard` run only when you type them** (`disable-model-invocation`). Asking in plain words no longer starts them.
- **More goes through the normal permission prompt.** `publish-package` pre-approves read-only checks only, so publish, tag and push ask first. `render-mermaid` and `/initialize-project-in-irl-beads` pre-approve their own script, not all of Bash or everything run through `uv`. `arch-sync` and `irl-beads` pre-approve named commands only, so beads writes and setup now prompt.
- **Every agent's tool list names only tools an agent can use.** Ten names that did nothing (`LS`, `EnterPlanMode`, `ExitPlanMode`, `TaskOutput`, `TeamCreate`, `TeamDelete`, `TaskCreate`, `TaskGet`, `TaskUpdate`, `TaskList`) are gone. `code-reviewer`, `security-lead`, `reality-checker` and the testing agents gain Bash and Skill, so a reviewer can run `git diff` and a tester can run a test. All of those except `test-strategist` and `qa-triage-lead` no longer have the Agent tool.
- `release-prep` takes a sign-off from anyone. A "not ready" stops the release, and a "ready" names the version. Without one it goes on; it no longer asks for a certificate.
- `secrets-sync` always hands the work to the Entropy agent. Every write now needs a dry run and your confirmation; before, the skill and the agent had different rules for that.
- **No plugin has a default license any more.** `legal-compliance-checker` called Apache 2.0 the house default, `public-readiness` called MIT the safe one. Both now read the repository's license, and ask if there is none.
- The beads guard blocks the command when it cannot run (`onFailure`, Claude Code 2.1.295) or cannot read its input, because it protects a private database. Its timeout is 15 seconds instead of 5.
- `teammate-gate` checks only the encoding of the Markdown a teammate wrote. Its checks for `.env` files and agent directories and its TaskCompleted hook are gone, and the `teammate_checks` names `env_files` and `agent_dirs` are ignored. The stop they asked for did not stop anything, and it hid the encoding check. `commit_guard` still blocks a staged `.env`.

### Added
- `workbench`: an experimental workflow, `/workbench:review-gate`, that runs the review gate of `new-goal-loop` from the same work orders. The manual lanes stay the default.
- `irl`: a temporary dispatch log. It records the date, the agent type and whether `model` was set for each Agent call, in the plugin's data directory, and nothing else. `dispatch_log.py summary` prints the counts.
- `workbench` and `agency`: eval cases for `claude plugin eval`.
- The git and beads guards now also check commands run with the PowerShell tool.
- `changelog-guard` can ask for another file than `CHANGELOG.md`: put `changelog: LOG.md` in the repository's `.version-guard.yaml`. The key was accepted before, but nothing read it. `release-prep` and `manual-test` use the same key, and `new-goal-loop` asks at setup which file is the changelog.
- `tools/set_version.py` writes one version into all five manifests, and `.version-guard.yaml` lists them.
- CI runs `claude plugin validate --strict` on the marketplace file and on each plugin, with a pinned Claude Code version.
- Tests for the plugins as a whole. They check every `hooks.json` (launch form, quoting, which tool calls start each hook, and that each script exists), testing standard S1 (every script has a test file), that no plugin refers to a file outside its folder, that only `irl` names another plugin or the homelab, that `core` contains no Python, that the versions agree and have a changelog heading, and that links and full names resolve.
- `CONTRIBUTING.md` explains how to run a plugin from your working tree with `claude --plugin-dir`.

### Changed
- **Unrelated tool calls start no hook process.** The guards on Bash, PowerShell, Edit and Write now have `if` filters, so a command that does not mention `git` or `bd`, or an edit to an ordinary file, no longer waits for them. Needs Claude Code 2.1.85; the PowerShell form needs 2.1.147. Older versions ignore the filter and run the hooks as before.
- `changelog-guard`, `version_guard` and `commit_guard` start faster: they no longer import pydantic and typer, and load YAML and semver support only when a repository needs it. Their commands, options and exit codes are the same.
- Advice on allowed calls now reaches Claude, as `additionalContext`: the warning after `git add` of a path that is usually ignored (at most ten lines), version advice, and formatter results. Before, it went to stderr, which Claude never sees when a hook succeeds.
- `version_guard` mentions missing version tags only on release commits, and no longer says "BLOCKED" when manifest versions disagree on a commit it allows.
- The orchestration cost policy is not added again when a session is resumed.
- **Goal loop (`new-goal-loop`).** Each review lane writes its full report once, to its report file, and answers with the verdict, blocking findings and path; the `SendMessage` copy is gone. Lanes are dispatched without `name:`, so they run as subagents rather than teammates. The kick-off line carries a turn limit (`or stop after N turns`). The Haiku warning applies to Haiku 4.5 only. The history scrub and the commit rules are described as work and reasons, so the loop is complete without any other plugin.
- `orchestration-cost-policy` covers effort levels, forks and passing a model to `Explore`. A process you chose, with its own review gate or model table, takes precedence over it.
- The Jira agent uses the repository's own branch and commit format where there is one.
- `trend-watch`, `market-scan` and the agents `competitor-scanner`, `lead-finder` and `tech-evaluator` use WebSearch and WebFetch instead of tools the plugin does not ship.
- `web-ui-automation-survey`, `web-ui-automation-components`, `likec4-dsl` and `manual-test` put their safety rules and index near the top and say to invoke the skill again after compaction.
- The ADHD output style describes its checklist without naming a task tool. It no longer skips a question, a confirmation or a stop that a skill asks for.
- Agents no longer claim to remember earlier runs; they keep no memory between them.
- The README lists the agents by the name you call them with. The old catalog had some that do not exist and missed others.
- The install instructions add the marketplace first, so they work on a machine that has never seen it. They also say that a repository's `enabledPlugins` does not install a plugin.
- `CLAUDE.md` holds only what every session here needs. The rules for agents and for releases are in `.claude/rules/`, and `AGENTS.md` points to them.

### Removed
- The auto-tag hook after every Bash command, which could act only on this repository, and the CI workflow and script that created the tags. Tags are now made with `claude plugin tag`.
- `tools/version_bump.py`, replaced by `tools/set_version.py`, and `tools/add_coordination_tools.py`, the one-off script that added the tool names removed above.
- `instructions-guard`. Claude Code discards the output of its event, so its warnings never appeared.
- `test-coverage-guard`, replaced by a test in the suite.
- This repository's own copies of the guards in `.claude/settings.json`, which ran on top of the plugin's.
- `.claudeignore`, which has no effect, here and in the `project-onboard` checklist.

### Fixed
- `render-mermaid` works on Windows: it finds `npx.cmd`, says so when `npx` is missing, opens the result with the default viewer, and refuses a path that `cmd.exe` would interpret (`& | < > ^ % "`).
- `version_guard` accepts pre-release versions. With conventional commits it called `2.0.0-rc.1` too low when the commits led to 2.0.0, and it took `2.0.0-rc.1` for a later tag than `2.0.0`.
- `version_guard` reads a quoted tag correctly. `git tag "v2.0.0"` was blocked as a mismatch, because the closing quote counted as part of the version.
- `publish-package` stops when the registry already has the version, not when the version has a tag. `release-prep` makes that tag, so the two never got to a publish when used in order.
- `secrets-sync` says that `bw-sync.sh` comes from your own infrastructure repository and finds the Bitwarden session itself; it and the Entropy agent looked for the session in a fixed file. It and the backfill reference name their agents in full.
- `prompt-refiner` no longer claims to run as `/refine`; there is no such command.
- `public-readiness` quotes the path of its script, so a space in the install path does not break it.
- The goal-loop workflow plan no longer says plugins cannot ship workflows.
- **A space in the install path no longer blocks every Bash, Edit and Write call.** Hooks start `uv` directly, without a shell that splits the path.
- A lock-file edit or a commit whose text contains a character outside the Windows code page (a curly quote, for example) is now checked. The hook used to fail while reading its input, which let the call through.
- A commit is no longer blocked as self-staging because the next line of the command holds `--all` or `-a`, and `git commit-graph` is not mistaken for a commit.
- The beads guard no longer blocks a document or an issue text that only mentions a `bd` command in a heredoc, unless the same command also runs a script.

### Security
- **The git guards recognize global options before the subcommand**: `git -C <dir> commit`, `git -c k=v commit`, `git -p commit` and `git --no-pager commit` were not checked. The commit is judged in the repository its own `-C` or `--git-dir` names, not that of another git command on the same line. A variable set earlier in the command (`WT=<dir>; git -C "$WT" commit`) is filled in. When the directory after `-C` or a `cd` still cannot be read, the command is allowed and Claude is told that it was not checked; the session's repository is no longer judged, or given a CHANGELOG template, in its place.
- The guards follow `Set-Location`, `Push-Location`, `sl`, `chdir` and `pushd` like `cd`. The git guards also follow the way back: `popd`, `Pop-Location` and `cd -`.
- `changelog-guard` checks the commit in `git commit ... && git push`; it looked only at the push.
- The git guards read quotes, escapes and comments by the rules of the shell that runs the command. An apostrophe or an escaped quote in a double-quoted message, or an apostrophe in a comment, no longer hides the commands after it. A subcommand on a continued line, or behind a heredoc tag (`cat <<EOF | git commit -F -`), is recognized.
- The beads guard reads PowerShell commands by PowerShell's rules, where a backslash is part of the path. `Set-Location C:\path\repo; bd dolt push` and the `Push-Location` form got past it.
- The beads guard finds a hop or a push inside `{...}`, behind a flag, a keyword, an assignment or a comment. A directory it cannot read, such as `Set-Location (Join-Path ...)` or `cd $(...)`, counts as the project.
- The beads guard also starts for `bd.exe`.
- `version_guard` needs `semver` 3.1.3 or later. Older versions can hang on a crafted version string (in `bump_build()`, which nothing here calls).

## [agency-1.31.2] - 2026-11-30

### Fixed
- **`/initialize-project-in-irl-beads` no longer reports a good setup as a failed command when the repository ignores one of its files.** In a repository whose `.gitignore` ignores `*.json`, `git add` exited 1 for the whole call because `.beads/metadata.json` was ignored; the script then said none of the seven files were staged (six were), exited 1, withheld every `NEXT:` step, and the non-zero exit made Claude Code drop the command's own instructions. Now `scripts/irl_beads.py init` asks `git check-ignore` first, stages what git will take, and reports each ignored file on an `ignored:` line with the rule that ignores it (`.gitignore:8 *.json`) plus a `NEXT:` step with the exact exception line. It never forces past an ignore rule. An ignored file is not a failure; a `git add` that fails for another reason keeps git's first message in the report and still lists the remaining steps.
- The command runs the script with the new `--report` flag: the script always exits 0 and prints its exit code as a last line (`exit: 3`), so the report and the command's instructions reach the model in exactly the cases that need attention.
- `--dry-run` names the files the repository would ignore, and both modes name the current branch and say when the working tree already has other changes (bd commits on whatever branch is checked out; the script undoes those commits there).
- The `bd-auto-commits` line no longer says "files left staged" just above a `files:` line that could say the opposite.

## [agency-1.31.1] - 2026-11-30

### Fixed
- **`scripts/irl_beads.py init` installs bd's own Claude Code hook.** 1.31.0 skipped bd's integration entirely, so `bd` printed "Install the beads plugin ... or run 'bd setup claude'" on every command, `bd setup claude --check` reported no hooks, and a session without the agency plugin got no beads context at start. `init` now adds `bd prime --hook-json` as a `SessionStart` hook in the project's `.claude/settings.json` (merged into what is there; a file that is not a JSON object is left alone and reported) and writes a short `.beads/PRIME.md`, which `bd prime` prints instead of its default text: about 860 bytes per session start instead of about 5,800. Both files are staged with the rest; where git ignores `.claude/settings.json` the hook is written for that clone only and the report says so. Rerun `/initialize-project-in-irl-beads` in a project set up with 1.31.0 to pick this up.
- The plugin's own `SessionStart` line now prints nothing in a project that primes itself this way, except the warning that the machine has no password yet.
- The managed `CLAUDE.md`/`AGENTS.md` block and the `irl-beads` skill point at `bd prime --export` for the full command reference, since `bd prime` now prints the short text.

## [agency-1.31.0] - 2026-11-30

### Added
- **`/initialize-project-in-irl-beads`** (`commands/`) -- sets up beads (`bd`) issue tracking for the current repository on the IRL homelab Dolt service (tailnet only), or repairs an existing setup. The command body runs the script at expansion time, so the model's whole job is to relay a report of about ten `key: value` lines and its `NEXT:` steps. It is user-invoked only (`disable-model-invocation`).
- **`scripts/irl_beads.py`** (standard library only; `status`, `login`, `init`, `verify`, `guard`, `session-start`) -- `init` derives the database name and issue prefix from the git remote, checks `bd`, the tailnet and the credentials, runs `bd init` in external-server mode with the password in the environment only, then undoes what `bd init` does on its own: it takes back the commits bd makes by itself (files stay staged), removes the Dolt remote bd points at the git remote, drops `sync.remote`, pins `export.auto: false`, moves the port to bd's port file, writes a ten-line managed block into `CLAUDE.md`/`AGENTS.md`, and verifies that nothing leads from the repository to the issues (no remote, no export file, no password in the tree, no `refs/dolt/*` on the git remote). Rerunning it repairs instead of reinitializing; a database that already existed is reported as `ATTACHED`, never overwritten. `login` moves the password from Bitwarden (fnox, then `bw`) into bd's credentials file without printing it.
- **Hooks** (`hooks/hooks.json`) -- `PreToolUse` runs `irl_beads.py guard` for Bash commands that mention `bd` (the hook's `if` filter): in a project on the IRL service it blocks `bd dolt push`, `bd dolt remote add`, `sync.remote`, turning JSONL export on and `bd export` into the repo; anywhere, it blocks `bd edit`, which opens an editor and hangs an agent. `IRL_BEADS_OVERRIDE=1` in front of a command lets an owner-requested one through. `SessionStart` runs `irl_beads.py session-start`: silent outside IRL beads projects, one to three lines inside one (one line when the project already runs `bd prime`).
- **`irl-beads` skill** -- a routing table from need to script, the handful of `bd` commands that cover daily use, and what to tell the owner for each "a person must act" report. Backfill and migration live in `references/` and load only when asked for.
- **`scripts/irl_beads_history.py`** (`digest`, `import`) and the **`beads-backfill-analyst`** agent (opus: it has to hold a whole chunk in mind and keep keys consistent) -- `digest` reads every commit, pull request, code marker and Claude Code session of the project and writes fixed-size chunk files under `<git-dir>/irl-beads/` (never tracked; credential-shaped strings redacted); one analyst reads one chunk and appends candidate issues as JSON lines; `import` validates them, merges duplicates by key, assigns ids that are a hash of the key (so a second import updates rather than duplicates), keeps original dates and loads them with `bd import`.
- Both scripts resolve `bd`, `git`, `gh`, `fnox` and `bw` from PATH only and refuse a program that sits in the working directory or the repository being set up (Windows searches the current directory first, and `init` runs `bd` with the password in its environment).
- Hardened after code review, before release: the guard follows `cd` and `bd -C` into a project and is no longer bypassed by quoting, global flags, leading whitespace or an in-repo `-o` target (quoted text is no longer mistaken for a command); `init` undoes bd's commits in a repository with no commit yet and after a failed `bd init`, replaces a rotated password from Bitwarden once, checks `git add`, and `--dry-run` writes nothing; `verify` finds a password under a JSON key and fails closed when the Dolt remote list cannot be read. The importer merges duplicate candidates the same way in any order (closed beats open, earliest start, latest end), keeps every id it handed out in `id-map.json` so siblings never renumber, uses 8-character ids and rejects collisions and mistyped fields; chunk files and issue titles are redacted too.
- **`tests/manual/MT-001-irl-beads-init-live`** -- the live half of the init test (real `bd`, real service, throwaway database), first run recorded.

## [agency-1.30.0] - 2026-11-23

### Fixed
- **`scripts/worktree_lifecycle.py`** -- the `WorktreeRemove` hook now deletes the worktree (Claude Code treats exit 0 as "removed" and never deletes a hook-created worktree or its branch), plus the branch when it is named after the directory; it refuses and exits 1 when the worktree has uncommitted or untracked files or commits that exist on no other local branch or remote-tracking ref, so unsaved work is kept. A bad payload still warns and exits 0 (via `parse_payload()`).
- **`hooks/hooks.json`** -- new `SubagentStop` hook (`worktree_lifecycle.py subagent-stop`) cleans up the finished subagent's own `.worktrees/agent-<agent_id>` worktree under the same safety rule, because Claude Code skips `WorktreeRemove` for subagent worktrees; it parses stdin with `parse_payload()`, always exits 0 with no stdout and never touches other agents' worktrees.

## [agency-1.29.0] - 2026-11-20

### Fixed
- **`scripts/worktree_lifecycle.py`** -- the WorktreeCreate and WorktreeRemove hooks fail with a message instead of a traceback. 1.28.1 made `create` read the worktree name from `name`, which is what Claude Code sends; the same bug was fixed a second time on another machine before that release was pulled there, and the two fixes are merged here. Both `create` and `remove` now parse stdin through `parse_payload()`: a payload that is not JSON or lacks the field gets a one-line stderr message listing the keys that did arrive (create exits 1, remove still exits 0). The `worktree_name` alias that 1.28.1 kept is dropped: the hook input never had that field. WorktreeRemove's `worktree_path` already matched. Regression tests in `tests/test_worktree_lifecycle.py` drive both commands with the payload shape Claude Code sends.
- **`scripts/config-tamper-guard.py` judges changes again (it never had).** The ConfigChange envelope carries `source` and an optional `file_path`; the payload model read `config_source` and `changed_keys`, which the hook input never had, so `config_source` was always empty and every change fell through to the audit-only `config_change_unjudged` branch (179 events across 10 projects in the local audit logs, none judged). It now reads `source`, judges user/project/local settings as designed (removing or modifying anything under `hooks` or `permissions.deny`, or turning `disableAllHooks` on, is blocked; additions pass; unreadable or non-object settings fail closed), and, when `file_path` is absent, reads the source's own settings file instead of an empty document that would have blocked every change. Audit entries keep the `config_source` key and drop `changed_keys`. Tests drive the `hook` command with the real envelope.
- **`scripts/elicitation-gate.py` reads the real Elicitation fields.** It read `server_name`, `request_type`, `parameters` and `result`; Claude Code sends `mcp_server_name`, `message`, `mode`, `url`, `elicitation_id`, `requested_schema` and, for the result, `action` and `content`. Configured `mcp.block_patterns` matched only empty values and never fired. Patterns are now searched in the request's server name, message, mode, url and requested schema (not in session fields such as `cwd`). The request audit records those fields; the result audit records the action and the names of the submitted fields, never their values. With no patterns configured (the default) nothing is declined, as before.
- **`scripts/worktree_lifecycle.py` no longer propagates `*.sample` hooks.** Git never runs them, but they passed the exec check (git's templates install them 0755, and on Windows `os.access(X_OK)` is true for every file), so every new worktree got git's inert sample hooks copied in.
- **The Bash guards follow Git Bash `cd /c/...` hops on Windows.** `_shared/git_ops.effective_cwd` could not resolve MSYS drive paths, dropped the hop and judged the session repo instead, so `changelog-guard`, `version_guard`, `commit_guard` and `auto-tag` could block (or allow) a command against the wrong repo. New `msys_to_windows()` translates `/c/x` (and `/C/x`) to `C:/x` on Windows only. Cygwin's `/cygdrive/c/x` is deliberately left alone: Git Bash cannot `cd` there, so the guards must not follow it either. Three changelog-guard tests that built JSON with f-strings (invalid escapes for Windows paths) now use `json.dumps`.
- **`scripts/teammate-gate.py` sends a teammate back only for files it wrote.** The encoding check (the one that exits 2 and makes the teammate retry) judged every changed `.md` in the session tree, so a teammate was looped on files it had not touched and must not touch. It now checks the files the teammate wrote with Edit/Write/NotebookEdit, read from its own transcript (`<session transcript>/subagents/agent-<agent_id>.jsonl`, an observed but undocumented layout), wherever they live; without that transcript it falls back to the whole tree. The `.env` and agent-directory checks still cover the whole tree.

### Security
- **The Bash guards judge every repo an optional `cd` hop may leave git in.** A hop counts as certain only when it runs unconditionally and only `&&` separates it from the git command (git then runs only if the cd succeeded). After `cd X; git commit` (or a newline, `||`, a background `&`, or a pipe on the cd itself), a failed cd still runs git, in the old directory, so the guards judged X while the commit landed in the session repo. New `_shared/git_ops.candidate_cwds()` / `resolve_repo_roots()` keep the pre-hop directories as candidates; `changelog-guard`, `version_guard`, `commit_guard` and `test-coverage-guard` judge each candidate repo and block if any blocks, and `auto-tag` skips tagging when the merged repo is ambiguous. `&&` chains, later pipelines and redirections like `2>&1` stay certain, so `cd X && ... && git commit` is judged as before. Flagged by a security review of the Git Bash path change; the gap predates it for any `cd` that can fail.

### Changed
- **`pyproject.toml` declares `[tool.uv] exclude-newer = "7 days"`.** `uv.lock` was resolved with that cooldown from a global uv setting on another machine; uv on a machine without it discards the lock ("removal of global exclude newer") and re-locks every dependency to its newest release on any `uv run`. With the setting in the repo, the committed lock is current everywhere.

## [agency-1.28.1] - 2026-11-09

### Fixed
- **`scripts/worktree_lifecycle.py`** -- the `WorktreeCreate` hook crashed on every real payload because `CreatePayload` required `worktree_name`, while Claude Code sends the worktree slug as `name`; the model now reads `name` (with `worktree_name` kept as an alias) and the new test feeds the documented payload shape.

## [agency-1.28.0] - 2026-10-27

### Added
- **`skills/manual-test/`** -- the org format for regression tests that cannot run in the automated suite (a live, audited system, a real remote, a human eye): `<testdir>/manual/MT-<nnn>-<slug>.md`, one tool call or manual action per step with a `jq -e` or exact-shape expected result, a declared live read budget (no retries, no polling), `<placeholder>`s resolved from the gitignored `mise.local.toml`, and an append-only logfmt `.results` log beside it. Procedures for writing, running, and retiring a test; every manual test names what blocks its automation (standard S5), and the active count is the debt the org drives to zero.
- **`TESTING.md`** -- `## Manual tests` points new entries at the skill's format; M1 migrates at its next change.

### Changed
- **`skills/release-prep/`** -- second Iron Law (no release with a failed, blocked, stale, or unrun manual test); new Step 4a runs every active `MT-*.md` through the `manual-test` skill after the bump and gates the release on a `result=PASS|SKIP` line for the version in the shell; Step 5 stages the `.results` files; two anti-patterns (no re-run to turn a FAIL into a PASS, no manual test in the automated gate); Step 7 reports the active manual-test count.

## [agency-1.27.0] - 2026-10-09

### Changed
- **`skills/new-goal-loop/`** -- the roadmap always ends with an attended **history scrub** phase: `public-readiness` over the working tree, full history, and commit messages, then `git filter-repo --replace-text` driven by the configured redaction term list, a force-push to every remote (internal mirrors included), and a re-clone. `GOAL.template.md` ships the row; `SKILL.md` Part 2 states the rule beside "Phase 0 is always scaffold" and asks for the project's secret-shaped identifiers to be added to the term list before the first commit.
- **`skills/new-goal-loop/templates/{CLAUDE-sections.template,security}.md`** -- public-repo hygiene is unconditional (every remote is public-bound) instead of `<If public:>`; the security lane must name leaks already in history so the lead records them for the scrub phase.
- **`skills/new-goal-loop/templates/seed-lessons.md`** -- two new seed lessons: the docs that describe a scrub leak the thing they scrubbed, and lane reports quote what they flag.

## [agency-1.26.0] - 2026-10-02

### Added
- **`skills/web-ui-automation-survey/`** -- explores a live, signed-in web app strictly read-only through the browser tool and writes an exhaustive Page -> Component -> Element survey report (`{app}-automation-survey.md`): platform facts, component trees with selectors, routines (`R-{AREA}-{VERB}`), user stories, route table, API surface, and a coverage matrix with Verified / Inferred / Not exercised / Not verified evidence labels. Ships an in-page helper block (`window.__sv`) for DOM dumps, network shape capture, and bundle grep that masks URLs, secrets, and ids; identifiers are kept in scratch and grepped out of the report before delivery.
- **`skills/web-ui-automation-components/`** -- turns that survey report into a drop-in folder of strictly typed TypeScript Puppeteer components, models, and page objects (no project scaffolding). Includes the shared `core/` files (base `Component`, typed errors, `poll`), a writes-off-by-default `sideEffects` guard, and the pre-delivery checks: dual `tsc` type-check, selector syntax check, fixture smoke run, and optional live selector counts.

## [agency-1.25.0] - 2026-09-07

### Added
- **`skills/likec4-dsl/`** -- the LikeC4 DSL/CLI skill, promoted from a local `~/.agents/skills` copy so every repo that enables `agency` gets it (template-repo v2 ships a LikeC4 workspace and expects it). Adds a tag-color note: tag `color` takes hex/rgb only, element `style { color }` takes the semantic tokens.
- **`commands/arch-sync.md`** -- `/arch-sync`: end-of-phase reconciliation of `docs/architecture/*.c4` with the code (heuristic gap report, confirmed edits, `mise run arch:gen`, stage). The gate proves the model is well-formed; this is the step that asks whether it is true.

### Changed
- **`skills/project-onboard/`** -- rewritten as a router: new repos are cut from `InfiniteRoomLabs/template-repo` and follow its README checklist; existing repos apply the delta by copying from the template; both end in `/new-goal-loop`. Drops the stale scaffolding blobs that blanket-ignored `.claude/` (reversed in infra 2026-08-27).
- **`skills/new-goal-loop/`** -- the design spec now requires an **Architecture** section listing the LikeC4 elements and relationships a project adds, changes, or removes, by FQN.
- **`CLAUDE.md`** Cross-Repo Integration now carries the canonical default plugin set (`agency`, `superpowers@claude-plugins-official`, `claude-md-management@claude-plugins-official`) plus `enabledMcpjsonServers`, and notes that `core@infinite-room-labs` never existed.

## [agency-1.24.2] - 2026-09-04

### Changed
- **`skills/new-goal-loop/`** -- the treadmill now stops when the approved roadmap is exhausted instead of mining its own backlog. Split the roadmap into *Approved roadmap* (the ceiling the loop runs) and *Proposed (needs user approval)* (follow-on work the review lanes surface, which the loop writes but does not run); self-advance only advances within approved rows and parks under `## Blocked on user` when none remain, reusing the 1.24.1 park mechanism. Motivated by freshbooks-tools, where an approved 6-phase roadmap self-extended to 11 phases and about $407 of extra teammate spend before the user retargeted GOAL.md by hand; every extension was useful, which is why nothing stopped it. Adds a failure-mode warning that an uncapped treadmill does not stop on its own.

## [agency-1.24.1] - 2026-09-03

### Changed
- **`skills/new-goal-loop/`** -- attended steps now park instead of poll. New lead rule and template section `## Blocked on user`: the lead writes the exact action only the user can take, commits, says so once, and stops with no further tool calls; the GOAL.md Done-when gains an "also done when blocked on user" clause so the built-in `/goal` evaluator clears the goal cleanly, and the harness's no-tool-use stop ends the loop even if it does not. Motivated by freshbooks-tools Phase 6, where a lead polling the remote for an attended tag push was re-prompted by the Stop hook every ~12 seconds for two hours (465 identical turns, about $61 at list price). Also documents the background-work deferral (30 min / 1 h / 2 h backoff) as the shape for long unattended waits, and that the model cannot clear a goal itself.

## [agency-1.24.0] - 2026-08-23

### Added
- **`docs/plans/2026-08-23-goal-loop-dynamic-workflow.md`** -- parked exploration plan for a workflow-native GOAL treadmill: the outer phase loop as a dynamic-workflow interpreter over GOAL.md (fresh context per agent() call), with the verified harness limits (attended stages, one-level nesting, resume cache staleness, plugin distribution) and a pilot plan.
- **`skills/new-goal-loop/`** -- installs the GOAL.md treadmill in any repo: a prescribed planning session (search-before-build, verified facts, locked-decisions spec), phase roadmap with model-tier rules (reviewers one tier above implementer; haiku never where approval is needed), and templates for every artifact -- GOAL.md, CLAUDE.md sections, progress doc, seed lessons, and the four-lane review-gate work orders (implementer, code-review, simplify, security, QA). Distilled from hoyle-re and freshbooks-tools. Registered in `registry.yaml`.

## [agency-1.23.1] - 2026-08-21

### Fixed
- **`scripts/_shared/git_ops.py`** -- the three git guard hooks (`changelog-guard`, `version_guard`, `commit_guard`) no longer traceback on commands like `P=~/repo; cd $P && git commit`: a `cd`/`git -C` hop whose target is not an existing directory (unset in-command shell var, missing dir) is now ignored instead of poisoning the resolved cwd, and `get_repo_root` never hands `subprocess` a directory it cannot chdir into. Regression tests in `tests/test_shared_git_ops.py`.

## [agency-1.23.0] - 2026-08-07

### Added
- **`skills/tmux-session-capture/`** -- ingest the user's pre-agent terminal context by capturing tmux pane scrollback with `tdump`. Covers the inline-composition pattern (`(tdump)`), the Claude Code TUI repaint caveat (agent conversations never land in tmux scrollback -- use session transcripts instead), and per-pane capture limits. Registered in `registry.yaml`.
- **`AGENTS.md`** -- Codex-facing repo brief pointing at `CLAUDE.md` as the authoritative convention source, with notes on translating Claude Code mechanisms to Codex equivalents.

## [agency-1.22.0] - 2026-08-07

### Added
- **Configurable redaction terms for `public-readiness`.** The skill now resolves its personal red-flag / redaction term list from configuration instead of the operator's session memory: `public_readiness.redaction_terms` / `redaction_terms_file` in CLAUDE.md YAML frontmatter at any scope (global -> parent -> project, set-UNION across scopes), plus a `PUBLIC_READINESS_TERMS_FILE` env override. New helper `scripts/resolve-redaction-terms.py` prints the unioned list (`--json` for source scopes and mappings); `old==>new` mapping-form terms feed `git filter-repo --replace-text` directly, unmapped terms default to flag-for-human-review. Design doc: `docs/plans/2026-08-07-public-readiness-redaction-term-config.md`.

### Changed
- **Scrubbed residual private strings from the working tree**: the `public-readiness` SKILL.md example now uses a placeholder IP instead of a real one; historical plan docs and a test docstring no longer embed the author's home directory path.
- `pyproject.toml` version resynced with `plugin.json` (had drifted at 1.20.1 vs 1.21.0).

## [agency-1.21.0] - 2026-07-04

### Added
- **`skills/orchestration-cost-policy/`** -- global standing rule: choose orchestration mechanism (inline / subagent fan-out / workflow) and model tier by results-per-token for the specific task. Includes a model-tier decision table, mechanism selection guidance, and token-hygiene rules. Registered in `registry.yaml`.
- **SessionStart context injection** for the policy: `hooks/orchestration-cost-policy.md` is emitted into context at session start via a new SessionStart hook entry, so every session carries the terse rule and a pointer to the full skill.

## [agency-1.20.1] - 2026-06-24

### Changed
- **README now tours the features, not just the agent catalog.** Added a Features section leading with the guardrail-hook enforcement layer (version, changelog, commit, config-tamper, test-coverage, and teammate gates), specialized agents, workflow skills, and output styles. Completed the Skills table to all 26 skills, grouped by purpose.
- **Aligned the install-time description** in `plugin.json` and the marketplace listing to match the README framing: "156+ specialized agents, guardrail hooks, and reusable engineering workflows." NEXUS orchestration and the SUMMON persona loader are now presented as experimental rather than headline features, since their future in this repo is unsettled.

## [agency-1.20.0] - 2026-06-23

Public-release preparation: the repository is now open-source under MIT.

### Added
- **MIT `LICENSE`** at the repo root; README license section updated to match (was "Private -- internal use").
- **`skills/public-readiness/`** -- a skill that codifies the pre-public-release audit: secret/topology leak scanning across the working tree **and** git history, license + OSS-health checks, doc-accuracy verification, and `git-filter-repo` history-scrub guidance. Registered in `registry.yaml`.
- **`.github/workflows/test.yml`** -- a Tests workflow that runs `uv run pytest` on every push and pull request. The suite was previously never executed in CI.
- **`scripts/_shared/hook_payload.py`** (`BashHookPayload`) and **`scripts/_shared/encoding.format_artifact_codepoints`** -- shared helpers extracted from duplicated code.

### Changed
- Humanized the README prose (replaced em-dashes, corrected the Architecture section to describe how agents are actually discovered).
- Corrected the agent count to `156+` across README, CLAUDE.md, `plugin.json`, and `marketplace.json`; fixed the ZK Steward role (Zettelkasten knowledge management, not zero-knowledge proofs); dropped "private marketplace" framing now that the repo is public.
- Moved `frontmatter_config.py` into `scripts/_shared/` to match the shared-module convention (7 importers updated).
- Renamed `worktree_lifecycle.check_env_files` to `check_worktree_env_files` to remove a name collision with the teammate-gate check.

### Removed
- **Spec Kitty** (`.kittify/`, 59 files) and all references in agent/skill/strategy docs -- no longer used.
- Two environment-specific deploy-secrets hooks (`pre-deploy-secrets-sync.sh`, `post-deploy-secrets-verify.sh`) and their `hooks.json` entries -- operator-specific glue that no-opped for every other user.
- Duplicated `ToolInput`/`HookPayload` models in five guards, `test-coverage-guard`'s private `_staged_paths()` (now reuses `_shared.git_ops.get_staged_files`), and several dead imports.

### Security
- Scrubbed internal infrastructure details from agent definitions **and rewrote git history** (`git-filter-repo`) so no past commit retains them: homelab IP address, internal `*.lab` domains, private sister-repo paths, and a personal identifier are now placeholders. No credentials were ever committed; the scrubbed values were network-topology and path disclosures.

## [agency-1.19.0] - 2026-06-22

### Added
- **`skills/tsdoc/` -- a skill for writing TypeScript doc comments the TS toolchain actually reads.** Codifies TSDoc conventions: one doc comment per declaration (interface/type/function **and** every member), no `@property` headers, no redundant `{Type}` annotations, `@param name - desc` / `@returns` form, `{@link}` cross-refs, ASCII-only. Explains the *why* -- the IDE (via the TypeScript language server) and TypeDoc both read per-declaration comments and ignore `@property`/`{Type}`; only the unused legacy `jsdoc` CLI consumes them, so a tidy consolidated `@property` header documents nothing the IDE shows on hover. Includes a before/after conversion, a diff-first workflow (recover substance from AI/JetBrains-generated comments before rewriting), and an optional `eslint-plugin-tsdoc` enforcement note. Registered in `registry.yaml`.

## [agency-1.18.0] - 2026-06-11

### Added
- **10 engineering workflow skills imported from Anthropic's `engineering` Cowork plugin v1.2.0** (installed via Claude Desktop, vendored from its local plugin cache): `architecture`, `code-review`, `debug`, `deploy-checklist`, `documentation`, `incident-response`, `standup`, `system-design`, `tech-debt`, `testing-strategy`. Each SKILL.md is upstream-verbatim plus marketplace `tags:` frontmatter (function/scenario/custom). `CONNECTORS.md` (the connector-placeholder reference the skills link to as `../../CONNECTORS.md`) is vendored at the repo root to keep those links resolving.

## [agency-1.17.0] - 2026-06-11

### Changed
- **`skills/persona-forge/SKILL.md` gains Phase 3.5: persist every forged persona to `~/.claude/agents/<persona-slug>.md`.** Persistence is now a standard step (agent-definition format: frontmatter + spec-as-system-prompt + one provenance line: forge date, task, Phase 2 kills), replacing the old optional "consider promoting" advice. Re-forges of the same role version the existing file in place. Promotion to a permanent marketplace agent in `agents/{division}/` stays a separate deliberate act for multi-use-proven specs. (First beneficiary: `story-gap-auditor-marta`, forged 2026-06-11 for the Employa-Bot story-corpus gap hunt.)
- **`skills/release-prep/SKILL.md` gains Step 0: check for repo-local release tooling.** The generic skill told agents to hand-edit manifest files, contradicting repo conventions like this repo's own `tools/version_bump.py` mandate -- and a repo attached via `/add-dir` does not auto-load its CLAUDE.md, so the convention was invisible. Step 0 now requires reading the target repo's CLAUDE.md and hunting for bump/release tooling before the generic steps; Step 4 defers to whatever Step 0 found. (Hit live during the v1.16.0 release of this very repo.)

## [agency-1.16.0] - 2026-06-11

### Fixed
- **`config-tamper-guard.py` actually works now -- full rework against the official ConfigChange spec.** The old hook treated the stdin payload as the new settings content, but ConfigChange delivers a METADATA ENVELOPE (`config_source`, `changed_keys`, `file_path`) -- so every legit settings change was diffed against the envelope and falsely flagged; worse, the snapshot was overwritten with the envelope even after a block, leaving the guard permanently blind. Rework: content is read fresh from the payload's `file_path`; snapshots are kept PER SOURCE (`settings-snapshot-{user,project,local}_settings.json`) so a local-settings change is never judged against a project baseline (the stale single-file snapshot is cleaned up at SessionStart); blocks do NOT advance the snapshot (Claude Code reverts the file, so the baseline stays true); weaken-detection is recursive (`find_weakenings`: removals/modifications at any depth under a protected key; additions always allowed; canonical-JSON multiset diff for lists, so list-of-dicts no longer raises TypeError); a kill-switch denylist (`enforcement.blocked_settings`, default `["disableAllHooks"]`) blocks dangerous ADDITIONS, including in a brand-new settings file; failure policy is fail-closed (any evaluation error exits 2, reverting the unjudged change); and blocked changes plus out-of-scope sources (`policy_settings`, `skills`) are audit-logged to `config-changes.jsonl`. The hooks.json source matcher is gone -- the script's `SOURCE_FILES` is the single owner of which sources are judged.
- **`_shared/paths.py` slug rule now matches Claude Code's.** `cwd_slug` replaced only `/` with `-`; Claude Code replaces EVERY non-alphanumeric character (verified live 2026-06-11: a session in `/tmp/slug.test_x` lands in `~/.claude/projects/-tmp-slug-test-x`, while our hooks had minted a ghost `-tmp-slug.test_x` dir one second earlier). Latent for all current dot-free repo paths; real for any dotted/underscored cwd -- audit logs and tamper snapshots were landing in a parallel dir Claude Code never reads.
- **Slug anchoring is now shared, not per-script.** New `_shared/paths.project_dir()` prefers `CLAUDE_PROJECT_DIR` over the process cwd, and `cwd_slug()`/`get_audit_dir()` key off it by default -- previously only `summon.py` did this (inline), so a ConfigChange fired from a subdir/worktree could resolve a different slug than the SessionStart snapshot, silently adopting a tampered file as a fresh baseline. `summon.get_state_dir` now delegates to the shared rule.

- **Guards are now cwd-aware -- cross-repo git commands are judged against the repo they target, not the session repo.** Observed live 2026-06-10: `cd <other-repo> && git commit` was falsely blocked because changelog-guard checked the SESSION repo's branch and staged index. New `_shared/git_ops.py` helpers: `effective_cwd(command, payload_cwd)` (resolves the payload `cwd` plus any `cd <path>` hops and `git -C <path>`, with offset-preserving quote masking so quoted text can't inject phantom `cd`s or stop resolution early), `get_repo_root(cwd)`, `resolve_repo_root(command, payload_cwd)` (the one hook entry point), and cwd params on `get_current_branch`/`get_latest_tag`/`get_staged_files`. All four guards (`changelog-guard.py`, `version_guard.py`, `commit_guard.py`, `test-coverage-guard.py`) now read the hook payload's `cwd` field and thread the resolved repo through every git call.
- **`git commit -a/-am/--all` is now rejected on protected branches** (new `is_self_staging_commit` + `stages_at_commit_time` in `git_ops.py`): self-staging commits record a different index than the one the guards inspected pre-commit -- the same staleness hole as combined add+commit, previously documented as an out-of-scope gap. `--amend` does not match.
- **Combined add+commit is no longer blocked on unprotected branches.** The staging-separation rule exists to serve the protected-branch checks; feature-branch commits now pass through. (changelog-guard checks its hard-coded protected set; version_guard checks its per-repo config.)
- **`test-coverage-guard.py` hook now uses skeleton-based command detection** (`runs_git_command`) instead of a raw-substring regex -- a commit MESSAGE mentioning "git commit" no longer triggers evaluation (same fix class as v1.15.1).
- **`auto-tag.py` no longer tags-and-pushes on text that merely mentions `gh pr merge`, on failed merges, or at the wrong commit.** The trigger matched the RAW command, so echoed text/heredocs could fire a hook that pushes release tags -- detection is now skeleton-based (`shell_command_skeleton`). PostToolUse fires for failed commands too: the hook now inspects the payload's `tool_response` and treats absent/ambiguous response data as failure (do nothing). The cwd split-brain is closed: the project dir comes from `resolve_repo_root(cmd, payload.cwd)` instead of `Path.cwd()`, and is threaded through `get_latest_tag` and `create_and_push_tag`. And since the local checkout is the stale feature branch right after a PR merge, the hook now fetches origin and tags the remote default branch head (`origin/HEAD`, falling back to the current branch's upstream) -- if detection fails it logs and skips rather than tag the wrong commit.
- **`teammate-gate.py` now validates the teammate's tree, not the hook process's.** `idle`/`completed` never read the stdin payload and ran `git status --porcelain` in the process cwd, so teammates in worktrees were judged against the WRONG TREE (security checks silently bypassed, or clean teammates blocked for other agents' files). Both entrypoints now parse the payload's `cwd` (malformed/missing input falls back to the process cwd), run git there, resolve file paths against it, and pass it to frontmatter config resolution. File discovery uses `git status --porcelain -z --untracked-files=all`: files inside new untracked directories are now seen, and spaced/quoted paths survive unmangled.
- **`summon.py` state files are no longer instantly stale.** `state create` minted a random `session_id`, so whenever `CLAUDE_SESSION_ID` was set, every state file mismatched at check time and SessionStart clean deleted LIVE personas. It now uses `CLAUDE_SESSION_ID` when present (random UUID fallback), per the implementation plan. The default state dir is keyed to `CLAUDE_PROJECT_DIR` (falling back to process cwd) so subshell/worktree invocations share one slug, and the state write is atomic (tmp file + `os.replace`). New `tests/test_summon.py` covers session-id sourcing, staleness, clean-if-stale, and write atomicity.
- **`worktree_lifecycle.py` creates `.worktrees/` at the repo root, and branchless payloads no longer crash.** `create` used `Path.cwd()` directly, so a session started in a subdirectory grew a nested `.worktrees/` there and hook propagation silently no-opped; it now resolves the root via `git_ops.get_repo_root`. `CreatePayload.branch` is optional (defaults to empty) to match the existing `if payload.branch:` guard instead of rejecting the payload outright.
- **`elicitation-gate.py` and `instructions-guard.py` no longer traceback on malformed stdin.** instructions-guard's hook exits 0 (advisory contract). elicitation-gate's `request` fails CLOSED when block patterns are configured -- it emits its decline, since a malformed payload must not become a bypass -- and exits 0 otherwise; `result` (audit-only) exits cleanly.
- **`_shared/changelog.py` reads `CHANGELOG.md` as UTF-8 explicitly** (both `read_text()` calls) instead of relying on the locale default encoding.

### Removed
- **`worktree_lifecycle.py` `clean_branches` config field.** Designed in the 2026-03-18 hook-enforcement architecture (opt-in destructive orphan-branch cleanup on WorktreeRemove) but never implemented -- dead config promising behavior that didn't exist. Dropped from `WorktreeConfig` and the design doc; orphaned merged branches are a manual `git branch -d` away.

### Changed
- **`README.md` now documents output style registration.** New "Output Styles" section: plugin-shipped styles register plugin-namespaced (`agency:ADHD Accessibility`); the plain style name silently falls back to the default style, and a project-level `outputStyle` in `.claude/settings(.local).json` overrides the user-level setting. Covers `/output-style` and `settings.json` activation paths. Found live 2026-06-11: both gotchas together kept the ADHD style from ever loading.
- **Guard hot path is cheaper**: repo resolution runs only after the is-this-git gates (non-git Bash calls spawn zero subprocesses again); `shell_command_skeleton` is lru_cached (it was recomputed up to 4x per invocation); version_guard resolves the branch once per hook fire and passes it into `evaluate()`; the staging-separation message and the protected-branches default regex are single shared definitions (`STAGING_SEPARATION_MESSAGE`, `PROTECTED_BRANCHES_DEFAULT`) instead of per-guard copies.
- **Deploy secrets-sync hook** -- aligned the Bitwarden session resolution order (env var -> secret manager -> local cache) with the operator's secrets tooling. (Hook later removed before open-sourcing; it was environment-specific operational glue.)

### Added
- **`agents/research/calm-company-underwriter.md`** -- first persona-forge graduate, promoted per the skill's "promote proven specs" path after the 2026-06-10 Employa-Bot viability engagement: a bootstrap-business viability underwriter with scar-derived heuristics (churn-on-success cohort math, structural-vs-keynote-away differentiator sort, attention-runway audit, institutional B2B2C costing), declared retained biases, named blind spots, and an out-of-character contract (bias footnote + personal-context-never-enters-repos rule). Registered in `registry.yaml`.
- **`docs/plans/2026-05-27-shellcheck-lint-hook-explore.md`** -- exploration prompt (not a committed plan): surface shellcheck findings automatically when agents write/edit `*.sh` -- investigate bash-language-server LSP vs a PostToolUse hook; pick up in a fresh session.
- **`docs/superpowers/plans/2026-05-27-changelog-merge-guard.md`** -- idea capture: `changelog-guard.py` guards `git commit` and `git push` on protected branches but a `git merge` into a protected branch sidesteps both (hit live). Sketches PostToolUse nudge + PreToolUse veto approaches.
- **`skills/persona-forge/SKILL.md`** -- new skill: forge the right worker before working. For any role-shaped task (analysis, review, writing, architecture, negotiation, teaching), generates 3-5 candidate personas, antagonistically attacks each for bias/blind spots, evolves survivors through at least two merge-attack-refine rounds into one optimal persona spec (with declared retained biases and named blind spots), then the parent agent adopts it for the work phase and closes with an out-of-character bias footnote. Proven specs can be promoted to permanent `agents/{division}/` definitions. Registered in `registry.yaml`.

## [agency-1.15.1] - 2026-05-27

### Fixed
- **Guard command detection no longer false-triggers on message text.** `changelog-guard`, `version_guard`, and `commit_guard` detected `git commit`/`git add` by substring-matching the raw command, so a commit whose *message* mentioned "git add" (or an echoed JSON payload containing "git commit") was misread -- e.g. the combined-add+commit rejection firing on a commit message that merely said "the git add step". New shared helpers in `_shared/git_ops.py` (`shell_command_skeleton`, `runs_git_command`, `is_combined_add_commit`) strip heredoc bodies and quoted spans before the detection regexes run, so they see command structure rather than argument/message text. All three guards now route their `git add`/`git commit`/`git tag`/`git push` detection and the combined-add+commit check through these helpers. Note: `git commit -a`/`-am` still bypass the combined check (no literal `git add` token) -- a pre-existing gap, documented in the helper, not addressed here.

## [agency-1.15.0] - 2026-05-27

### Added
- **`TESTING.md`** -- first testing documentation for the repo: how to run the suite, the layout/loader conventions, how to drive hook entrypoints, five testing standards (S1 coverage, S2 pure-core/thin-adapter, S3 hook exit-code contract, S4 hermetic+deterministic, S5 manual tests as tracked debt), and a "Manual Tests" section. First manual entry M1 documents the changelog-guard push protection end-to-end check (real repo + bare remote on `/dev/shm`), which S4 keeps out of the automated suite until a hermetic remote fixture exists.
- **`scripts/test-coverage-guard.py`** -- machine-enforces standard S1: blocks a commit that adds a top-level `scripts/*.py` without its matching `tests/test_<name>.py` (tracked or staged). Renames/modifies and `scripts/_shared/` are skipped; an `EXEMPT` set allows opt-outs. Pure core `evaluate(added, present)` with an injected presence check (S2/S4); covered by `tests/test_test_coverage_guard.py`. Wired **only** in this repo's `.claude/settings.json` (PreToolUse/Bash) -- deliberately NOT in the plugin's `hooks/hooks.json`, so the agent-ops-specific convention never fires in the other repos the agency plugin is installed in.

### Changed
- **`.gitignore`** -- `.claude/` contents stay ignored, but `.claude/settings.json` (and `.claude/.gitignore`) are now re-included so the shared project hook config is committed; `.claude/settings.local.json` remains personal/ignored.
- **`CLAUDE.md`, `README.md`** -- point to `TESTING.md` for testing and standards.
- **`.claude/settings.json`** -- consolidated the repo's dev-time PreToolUse guards (changelog-guard, version_guard) from personal `settings.local.json` into the shared, committed `settings.json` alongside test-coverage-guard, so every clone dogfoods the same guards while developing agent-ops.
- **`tests/test_changelog_guard.py`** -- assert the block messages actually instruct editing the generated template: the commit path warns the example is a placeholder (`placeholders`, `must not be committed as-is`), and the push generate-path tells the agent to `Edit it` and delete the `example block`.

## [agency-1.14.0] - 2026-05-27

### Added
- **`scripts/changelog-guard.py`** now guards `git push` in addition to `git commit`. When a push targets a protected branch (`main`/`master`/`release/*`) and the repo has no **tracked** `CHANGELOG.md`, the PreToolUse hook blocks it (exit 2). Closes the gap where you clone an existing repo with no changelog, branch, merge locally into `main`, and push -- none of those commits ever tripped the commit-time guard on a protected branch. The push check is laxer than the commit check by design: it only requires the changelog *exist as a tracked file*, since push time can't cheaply diff against the remote. New `resolve_push_targets()` parses the refspec (handles `git push`, `origin main`, `HEAD:main`, `:main` deletes, `--delete`, `--tags`, `--all`/`--mirror`), `evaluate_push()` runs the check, and a `push-check --command "..."` CLI command supports manual runs. A template is generated when `CHANGELOG.md` is absent from disk; the block message spells out the add/commit/push sequence (a generated-but-uncommitted file does not unblock the push).

## [agency-1.13.1] - 2026-05-20

### Fixed
- **`scripts/commit_guard.py`** -- `build/` no longer trips a false positive on non-Java repos. The pattern now requires evidence of a Gradle/Maven project (`build.gradle`, `pom.xml`, `gradlew`, `mvnw`, etc., at root or in any module) before flagging. Reasoning: `build/` is Gradle's canonical output dir, but many repos use `build/` for shell scripts, Docker build contexts, or CI helpers (e.g. amborle/featmap's `build/build_webapp.sh`) -- the basename alone is ambiguous. Mirrors the same predicate pattern already used for `packages/` (.NET vs. JS workspace).

### Added
- **`docs/superpowers/`** -- captures the plan and design spec behind the commit-guard predicate fix (`plans/2026-03-26-commit-guard.md`, `specs/2026-03-26-commit-guard-design.md`) so future passes have the reasoning, not just the diff.

## [agency-1.13.0] - 2026-05-18

### Added
- **Cross-agent coordination tools** added to all 155 agent frontmatters. Tier 1 (every agent): `SendMessage`, `TaskCreate`, `TaskGet`, `TaskUpdate`, `TaskList`, `TaskOutput` -- so any specialist can address peers by name and read/write the shared task board. Tier 2 (14 leads/orchestrators: CEO, Orchestrator, Reality Checker, CTO, VP Eng, DevOps Manager, Security Lead, Incident Commander, Studio Producer/Operations, Project Shepherd, QA Triage Lead, Test Strategist, Sprint Prioritizer): additionally `TeamCreate`, `TeamDelete`, `TaskStop` -- team-spawn and task-kill authority that maps to org-chart seniority. Converts the agency from a parent-only spawn tree into a peer-to-peer graph with a shared work board.
- **`tools/add_coordination_tools.py`** -- idempotent bulk-edit script that classifies agents by relative path, preserves original tools-list format (bracketed vs comma), and skips any agent already holding the full additive set. Safe to re-run as new agents land.

## [agency-1.12.2] - 2026-05-01

### Changed
- **CLAUDE.md** documents the release workflow: which files carry which version, when each bump level applies, and that `tools/version_bump.py` is the canonical way to update them. Future agents/sessions should use the script, not hand-edit, so plugin.json and pyproject.toml stay in sync and `uv.lock` gets refreshed.

## [agency-1.12.1] - 2026-05-01

### Added
- **`tools/version_bump.py`** -- repo-internal version bumper that updates `pyproject.toml`, `.claude-plugin/plugin.json`, and the agency entry in `.claude-plugin/marketplace.json` independently, with `--plugin`, `--pyproject`, `--marketplace`, and `--all` flags accepting `major|minor|patch` or `set:X.Y.Z`. Refreshes `uv.lock` automatically when `pyproject.toml` is touched. Warns when plugin and pyproject would diverge (the version-guard hook would block the resulting commit). Lives under `tools/` to flag it as not part of any plugin distribution surface.
- **`tests/test_version_bump.py`** -- 16 tests covering bump-level parsing, `set:X.Y.Z` overrides, file round-trips, and the typer-driven end-to-end paths (all/plugin-only/marketplace-only/dry-run/no-args).

## [agency-1.12.0] - 2026-05-01

### Added
- **`render-mermaid` skill** (`skills/render-mermaid/`) -- renders a mermaid diagram (from a `.mmd` file or piped stdin) and opens it in the user's default viewer. Defaults tuned for Linux + sandboxed browsers: PDF output (vector + baked fonts so text survives mermaid's CSS-variable rendering quirks in `eog`/Loupe and system dark mode), output written to `~/Downloads/` so snap/flatpak Firefox can read it, Puppeteer launched with `--no-sandbox` so Ubuntu 23.10+ AppArmor doesn't block Chromium. Description scoped tightly: triggers on "render/visualize/view/open/show me as a diagram" only -- not on plain mermaid authoring -- so it doesn't burn tokens when the user is just writing or editing mermaid source.
- **`scripts/templates/`** convention extended: skill-local helpers may now ship as siblings of `SKILL.md` (e.g. `skills/render-mermaid/render_mermaid.py`) rather than under `scripts/`. Inline PEP 723 dependency headers keep them runnable via `uv run`.

## [agency-1.11.1] - 2026-05-01

### Changed
- **CHANGELOG header** now matches the canonical Keep a Changelog 1.1.0 + Semantic Versioning 2.0.0 two-paragraph block emitted by `scripts/templates/CHANGELOG.template.md`. Project-specific phrasing ("agent-ops marketplace") preserved.

## [agency-1.11.0] - 2026-05-01

### Added
- **CHANGELOG bootstrap in `scripts/changelog-guard.py`** -- when committing on a protected branch with no `CHANGELOG.md` present, the guard now writes an example template to the repo root before blocking. The block message instructs the agent to keep the canonical 5-line header (title + Keep a Changelog + Semantic Versioning paragraphs), delete the example block, and replace it with real release entries.
- **`scripts/templates/CHANGELOG.template.md`** -- standalone artifact owning the template body. Single `{{DATE}}` placeholder; demonstrates all six Keep a Changelog section names (Added, Changed, Deprecated, Removed, Fixed, Security) across two example patch releases of a fictional `widget` CLI, plus an HTML comment describing what to keep and what to replace.
- **`tests/test_changelog_guard.py`** -- 10 tests covering template rendering, `{{DATE}}` substitution, file generation, and every branch of `evaluate()` including the no-overwrite guarantee when an existing CHANGELOG is present but unstaged.

## [agency-1.10.2] - 2026-05-01

### Added
- **Python dev environment** (`pyproject.toml`, `pyrightconfig.json`, `.zed/settings.json`) -- declares dev-only dependency manifest (`pydantic`, `typer`, `semver`, `pyyaml`, `pytest`) so editor LSPs (basedpyright/pyright) resolve imports for `scripts/` and `tests/`. Runtime scripts still use PEP 723 inline dependency headers and run via `uv run`. `pyrightconfig.json` pins venv path; `.zed/settings.json` forces basedpyright with `extraPaths=["scripts"]`.
- `.venv/` to `.gitignore`.

### Fixed
- **Builtin shadowing in `scripts/summon.py`** -- the Typer command `def list(...)` shadowed `builtins.list` at module scope, causing every `list[X]` annotation in the file to resolve to the function rather than the type. Renamed to `def list_agents` with `@app.command(name="list")` so the CLI surface is unchanged. Removed unused `import hashlib`.

## [agency-1.10.1] - 2026-04-30

### Changed
- **Marketplace entry** (`.claude-plugin/marketplace.json`) -- bumped agency plugin entry from 1.2.0 to 1.2.1 so the marketplace catalog reflects the commit-guard hotfix.

### Fixed
- **commit-guard `packages/` false positive** (`scripts/commit_guard.py`) -- the `.NET: packages/` rule was blocking commits in pnpm/npm/yarn/lerna/nx/turborepo workspaces where `packages/` is the standard source root. Heuristic now requires real .NET evidence (`.csproj`/`.sln`/`global.json`/`NuGet.Config`/legacy `<packages>` element in a csproj) before flagging, and skips entirely when JS workspace evidence is detected. Other .NET artifact dirs (`bin/`, `obj/`) remain unconditionally blocked. Reproduction case: `claudesync` repo at `~/projects/infinite-room-labs/claudesync` could no longer commit `packages/core/src/sync/state.ts`.

### Added
- **commit-guard regression tests** (`tests/test_commit_guard.py`) -- 18 tests covering pnpm/npm-workspaces/lerna/nx/turbo allowlists, modern + legacy `<packages>` .NET repos, unconditional `bin/`/`obj/` blocking, and detector unit coverage.
- **`requires` predicate field on `IgnoredPattern`** -- per-pattern context gate, evaluated once per repo and cached. Future ambiguous patterns can opt in without touching `find_violations`.

## [agency-1.10.0] - 2026-04-02

### Added
- **ADHD Accessibility output style** (`output-styles/adhd.md`) -- first-class output style replacing the old skill-based approach. All 9 behavioral rules (micro-chunking, reduced decisions, response brevity, momentum preservation, progress dopamine, context anchoring, anti-rabbit-hole guardrails, time awareness, sensory-friendly formatting) baked in with recommended defaults. Activate via `/config` -> Output style -> ADHD Accessibility.
- **Output styles support** in `plugin.json` -- `outputStyles` field pointing to `./output-styles/` directory

### Removed
- `skills/accessibility-adhd/SKILL.md` -- replaced by the ADHD output style
- `commands/init-adhd.md` -- no longer needed; output styles are selected via `/config`
- `scripts/accessibility-config.py` -- SessionStart hook detection no longer needed
- `accessibility-config.py` entry from SessionStart hooks in `hooks.json`
- `accessibility-adhd` and `init-adhd` entries from `registry.yaml`

### Changed
- `docs/guides/accessibility-adhd.md` rewritten to document the output style approach with migration instructions from the old skill-based system

## [agency-1.9.0] - 2026-03-26

### Added
- **7 new agents** closing coverage gaps across the software-house lifecycle:
  - `integration-engineer` (engineering) -- third-party SaaS integrations (Stripe, OAuth, S3, etc.)
  - `requirements-engineer` (product) -- structured requirements elicitation, PRDs, user story maps
  - `lead-finder` (research) -- ICP matching, prospect scoring, pipeline entry point
  - `debugger` (engineering) -- hypothesis-driven bug investigation with IRL stack awareness
  - `retro-facilitator` (project-management) -- sprint retros, kaizen metrics, action item tracking
  - `test-strategist` (testing) -- test pyramid selection, risk-based coverage targets
  - `qa-triage-lead` (testing, haiku) -- defect lifecycle, severity classification, routing
- **4 NEXUS quality gates**: scoping-complete, planning-complete, build-complete, release-readiness certificate
- **4 NEXUS-Micro runbooks**: post-deploy-handoff, sprint-planning, ux-design-sprint, support-escalation
- **12 handoff contracts** added to agents (proposal-strategist, project-shepherd, deal-strategist, feedback-synthesizer, outbound-strategist, requirements-engineer, integration-engineer, lead-finder, debugger, retro-facilitator, test-strategist, qa-triage-lead)
- Pricing and effort estimation workflow in proposal-strategist
- Communication setup section in project-shepherd (channel taxonomy, meeting templates, status reports, escalation matrix)
- Invoicing capabilities in financial-controller (invoice templates, AR aging, payment reminders)
- Contract drafting in legal-compliance-checker (NDAs, SOW terms, open-source license guidance)

### Changed
- **Renamed** `finance-tracker` -> `financial-controller` (support/) -- added Write/Edit tools, invoicing
- **Renamed** `autonomous-optimization-architect` -> `ai-cost-optimizer` (engineering/) -- narrowed to AI cost focus
- **Moved** `workflow-optimizer` from testing/ to project-management/ -- added Write/Edit tools, Lean/Six Sigma focus
- **Moved** `accounts-payable-agent` from specialized/ to support/ -- removed crypto rails, added Stripe
- **Fixed** `incident-response-commander` -- replaced PagerDuty with Alertmanager/Grafana/Loki, simplified escalation for solo founder
- **Fixed** `database-optimizer` -- added ORM awareness, IRL stack specifics, handoff contract
- **Fixed** `outbound-strategist` -- added Write tool, Deal Briefing handoff to deal-strategist
- **Fixed** `analytics-reporter` -- added cross-cutting tag for discoverability
- Cleaned emoji headers from 13 agency-import agents
- Removed `agency-import` tag from 13 customized agents
- Fixed encoding violations (U+2013, U+2014, U+2192) in 7 files

### Removed
- **Retired** `infrastructure-maintainer` (support/) -- merged useful content into infra-engineer

## [agency-1.8.0] - 2026-03-26

### Added
- **Commit guard script** (`scripts/commit_guard.py`) -- data-driven PreToolUse/PostToolUse guard that blocks commits containing files that should be gitignored (build artifacts, dependency directories, secrets, OS junk). Pattern table covers Python, Node, PHP, Ruby, Rust, Java/JVM, .NET, and General ecosystems.
  - `post` subcommand (PostToolUse): warns on stderr after `git add` if staged files match ignored patterns
  - `pre` subcommand (PreToolUse): blocks `git commit` with exit 2 if staged files match ignored patterns
  - `check` subcommand (manual): prints violations and exits 1, or reports clean and exits 0
  - `rules` subcommand: prints the active pattern table grouped by ecosystem
  - Registered `commit_guard.py pre` in PreToolUse Bash hooks (after `version_guard.py`, before `pre-deploy-secrets-sync.sh`)
  - Registered `commit_guard.py post` in PostToolUse Bash hooks (after `auto-tag.py`, before `post-deploy-secrets-verify.sh`)
  - Added `commit-guard` entry to `registry.yaml` scripts section

## [agency-1.7.0] - 2026-03-24

### Added
- **Format files hook** (`scripts/format_files.py`) -- data-driven PostToolUse formatter and PreToolUse guard for Edit/Write tools. Add new formatters or block rules by editing the RULES table -- no hook registration changes needed.
  - PostToolUse: auto-runs `terraform fmt` on `.tf` files after edits
  - PreToolUse: blocks direct edits to lock files (pnpm-lock.yaml, package-lock.json, yarn.lock, uv.lock, composer.lock, Cargo.lock, poetry.lock, Gemfile.lock)
  - Includes `rules` subcommand to print the active rule table for debugging

## [agency-1.6.0] - 2026-03-20

### Added
- **Entropy agent** (`agents/engineering/entropy.md`) -- secrets lifecycle manager that watches Bitwarden, syncs to Ansible Vault/K8s targets, enforces rotation policy, and alerts on drift
- **Secrets-sync skill** (`skills/secrets-sync/`) -- user-invocable workflow for syncing secrets from Bitwarden to infrastructure targets
- **Pre-deploy secrets sync hook** (`hooks/pre-deploy-secrets-sync.sh`) -- PreToolUse hook that triggers secret sync before deployment commands
- **Post-deploy secrets verify hook** (`hooks/post-deploy-secrets-verify.sh`) -- PostToolUse hook that verifies secrets match after deployments

### Changed
- **Orchestrator agent v2** (`agents/core/orchestrator.md`) -- major rewrite adding agent coordination patterns (parallel spawning, background agents, SendMessage continuations, worktree isolation), subagent selection tables, NEXUS integration section, hook compliance awareness, and 6th iron law ("never combine unrelated changes")
- Updated orchestrator registry description to include trigger text for subagent selection
- Updated CLAUDE.md with Entropy agent documentation and engineering division details

## [agency-1.5.0] - 2026-03-19

### Changed
- Grant Agent tool to all 148 agents for universal orchestration -- every agent can now spawn subagents and teams, enabling mesh-style self-organization instead of requiring escalation through managers

## [agency-1.4.1] - 2026-03-19

### Changed
- Grant Agent tool to all 12 managing agents, enabling delegation through the org chart hierarchy: CEO, Orchestrator, CTO, VP of Engineering, DevOps Manager, Incident Response Commander, Studio Producer, Project Shepherd, Studio Operations, Sprint Prioritizer, Sales Coach, Finance Tracker

## [agency-1.4.0] - 2026-03-19

### Added
- **Shared changelog parsing library** (`scripts/_shared/changelog.py`) -- reusable CHANGELOG.md parser following the Apache Commons shared-utilities pattern. Two public functions: `get_latest_changelog_version()` and `has_content_under_header()`.
- **Auto-tag hook** (`scripts/auto-tag.py`) -- PostToolUse hook that detects `gh pr merge` commands and automatically creates + pushes a git tag when CHANGELOG version is ahead of the latest tag. Includes `ci` subcommand for GitHub Actions.
- **Auto-tag GitHub Action** (`.github/workflows/auto-tag.yml`) -- triggers on pushes to main that touch CHANGELOG.md or plugin.json, runs `auto-tag.py ci` to create tags.
- PostToolUse hook registration in hooks.json (14 event types total)

### Changed
- Refactored all 10 scripts to use `_shared/` utility modules (git_ops, dotted, encoding, paths, audit, summon_state)

### Fixed
- `worktree_lifecycle.py` slug computation no longer incorrectly lstrips the leading slash (uses `_shared.paths.cwd_slug`)

## [agency-1.3.0] - 2026-03-18

### Added
- **Shared frontmatter config library** (`scripts/frontmatter_config.py`) -- extracts CLAUDE.md hierarchy resolution into a reusable module (idea 73). Three public functions: `resolve_config()`, `resolve_typed()`, `resolve_frontmatter()`. Deep-merge semantics with last-wins. `home_override` parameter for testing.
- **Instructions guard** (`scripts/instructions-guard.py`) -- InstructionsLoaded hook validating UTF-8 encoding and detecting [PLACEHOLDER] markers when CLAUDE.md/rules files load into context. Advisory only.
- **PostCompact recovery** (`scripts/postcompact-recovery.py`) -- PostCompact hook verifying critical context survived compaction. Checks agent persona and configurable reinject strings against compact summary. Writes audit JSONL.
- **Config tamper guard** (`scripts/config-tamper-guard.py`) -- ConfigChange hook with two-phase design: snapshots settings.json at SessionStart, diffs against cache on ConfigChange. Blocks removal of protected keys (hooks, permissions.deny) via JSON decision format.
- **Worktree lifecycle** (`scripts/worktree_lifecycle.py`) -- WorktreeCreate hook that replaces default worktree creation, propagates git hooks from main repo, checks for .env files. WorktreeRemove hook for audit logging.
- **Stop failure audit** (`scripts/stop-failure-audit.py`) -- StopFailure hook writing structured JSONL audit entries when sessions crash from API errors. Fire-and-forget.
- **Teammate gate** (`scripts/teammate-gate.py`) -- TeammateIdle/TaskCompleted hook validating subagent output. Discovers changed files via git status. Exit 2 for fixable violations (retry), continue:false for security violations (hard stop).
- **Elicitation gate** (`scripts/elicitation-gate.py`) -- Elicitation/ElicitationResult hook for MCP audit logging and optional blocking via hookSpecificOutput action:decline.
- hooks.json expanded from 3 to 13 event types (SessionStart, InstructionsLoaded, PreCompact, PostCompact, ConfigChange, WorktreeCreate, WorktreeRemove, PreToolUse, StopFailure, TeammateIdle, TaskCompleted, Elicitation, ElicitationResult)
- New frontmatter config namespaces: `enforcement`, `compaction`, `worktree`, `audit`, `mcp`
- 46 new tests across 8 test files

### Changed
- `accessibility-config.py` refactored to use shared frontmatter config library (174 -> ~60 lines, no behavior change)

## [agency-1.2.0] - 2026-03-15

### Added
- **Version guard hook** (`scripts/version_guard.py`) -- PreToolUse hook enforcing semver consistency between manifests, git tags, and CHANGELOG on protected branches. Two-tier enforcement: Tier 1 (always on) validates manifest-tag-changelog sync; Tier 2 (opt-in) uses conventional commits to compute expected versions with asymmetric comparison.
- `.version-guard.yaml` config file support for cross-repo portability
- Manifest auto-detection for package.json, pyproject.toml, Cargo.toml, composer.json, and .claude-plugin/plugin.json
- 38 tests covering all enforcement paths
- Implementation plan at `docs/plans/2026-03-15-version-guard-implementation.md`

## [agency-1.1.0] - 2026-03-15

### Added
- **ADHD accessibility skill** (`skills/accessibility-adhd/`) -- behavioral overlay that adapts Claude's communication style with 9 independently configurable behaviors: micro-chunking, reduced decisions, response brevity, momentum preservation, progress dopamine, context anchoring, anti-rabbit-hole guardrails, time awareness, and sensory-friendly formatting
- **`/init-adhd` command** (`commands/init-adhd.md`) -- guided setup wizard for configuring ADHD mode via CLAUDE.md YAML frontmatter
- **Accessibility config detector** (`scripts/accessibility-config.py`) -- parses CLAUDE.md frontmatter for auto-activation via SessionStart hook
- **User guide** (`docs/guides/accessibility-adhd.md`) -- configuration reference, behavior examples, preset recipes, and troubleshooting
- SessionStart hook for automatic ADHD mode detection from CLAUDE.md frontmatter

### Fixed
- Changelog guard now outputs errors to stderr and blocks combined `git add + commit` in a single command
- Removed explicit agent paths from `plugin.json` (uses auto-discovery)
- Fixed `marketplace.json` source path to `./` for schema compliance
- Restored `marketplace.json` for plugin discovery

## [agency-1.0.0] - 2026-03-12

### Changed
- **BREAKING**: Replaced multi-plugin structure (core, engineering, operations, research, finance) with single `infinite-room-labs@agency` plugin
- Reorganized agents into 14 division directories under `agents/` (core, engineering, design, marketing, sales, paid-media, product, project-management, testing, support, research, spatial-computing, game-development, specialized)
- Moved scripts from `plugins/core/scripts/` and `plugins/engineering/scripts/` to `scripts/`
- Moved skills from `plugins/*/skills/` to `skills/`
- Moved commands from `plugins/*/commands/` to `commands/`
- Merged hooks from multiple plugins into single `hooks/hooks.json`
- Updated `summon.py` namespace discovery from `plugins/*/` to `agents/*/` divisions
- Renamed "plugin" terminology to "division" in summon.py and related tools
- Updated `find-agent` command to scan division-based structure

### Added
- **148 specialized agents** (up from 14) across 14 business divisions
- Imported 130+ agents from Agency Agents (MIT) open-source project with IRL frontmatter
- Merged 14 overlapping agents combining IRL governance with Agency personality depth
- **NEXUS orchestration system** replacing `/devops-team`:
  - `/nexus` -- Full 7-phase pipeline for complete product lifecycle
  - `/nexus-sprint` -- Focused 2-6 week feature/MVP builds
  - `/nexus-micro` -- Lightweight 1-5 day tasks with pre-built runbooks
- `strategy/` directory with NEXUS reference material (doctrine, playbooks, runbooks, coordination templates)
- New divisions: design, marketing, sales, paid-media, product, project-management, testing, support, spatial-computing, game-development, specialized
- Core division agents: CEO (merged), Orchestrator, Reality Checker
- PreToolUse hook for changelog-guard (commit protection on protected branches)
- CONTRIBUTING.md with merged agent design guidelines
- Comprehensive README.md with full agent catalog

### Removed
- `plugins/` directory structure (replaced by flat layout)
- `.claude-plugin/marketplace.json` (replaced by single `plugin.json`)
- Individual plugin `plugin.json` files (5 files)
- `/devops-team` skill (replaced by `/nexus`)
- `plugins/operations/TODO.md` and `plugins/finance/TODO.md` (operations and finance agents now in specialized/support divisions)

## [core-0.2.0] - 2026-03-11

### Added
- **SUMMON runtime agent loading system** (`/load-agent`, `/end-agent-session`)
- `summon.py` CLI with 6 subcommands: list, discover, info, validate, state (create/check/clean/delete/reminder)
- `load-agent` skill with multi-phase flow: parse input, discovery, state check, persona injection
- `end-agent-session` skill for clean session teardown
- `load-agent` and `end-agent-session` thin-router commands
- SessionStart hook for stale state cleanup
- PreCompact hook for persona persistence after context compaction
- CLAUDE_SESSION_ID-based staleness detection with 24h TTL fallback
- Dynamic plugin namespace discovery from `plugins/*/` directories
- 35 tests covering all CLI subcommands
- 4 new entries in `registry.yaml` (2 skills, 2 commands)
