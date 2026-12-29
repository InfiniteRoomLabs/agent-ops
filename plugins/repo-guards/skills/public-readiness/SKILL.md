---
name: public-readiness
description: "Use when taking a private repo public, open-sourcing internal tooling, or auditing a repo before flipping its visibility. Triggers on 'make this public', 'before we open-source', 'is this safe to publish', 'public readiness review', or preparing a repo for a marketplace/showcase. Covers secret/topology leak scanning (working tree AND git history), license and OSS-health checks, doc accuracy, and history-scrub guidance."
argument-hint: "[repo path]"
tags:
  function: [engineering]
  scenario: [open-source, release-management]
  custom: [security, secrets, oss-health, public-release, git-history]
---

# Public Readiness Review

Audit a repository before it goes public. Find what must not ship (leaks), what must exist (license, community files), and what is wrong (stale docs) -- then scrub leaks from history, not just the working tree.

## Iron Law

**A WORKING-TREE FIX IS NOT A FIX. Leaks live in every past commit.** Deleting a secret from `HEAD` leaves it in history, branches, and tags. Nothing is "ready" until the CRITICAL leak list is empty across **all reachable history on every remote**. Never flip visibility to public while a CRITICAL item is open.

## Order matters: scrub while you still can

Check visibility first. The fix is free before publication and lossy after.

- **Private, 0 forks, never public** -> rewriting history now means nobody ever saw the leak. Do it before flipping public.
- **Already public / forked / mirrored** -> assume the data is out (cached, cloned, indexed). Rewrite still helps the future, but treat any real credential as compromised and **rotate it**, do not just delete it.

```bash
gh repo view OWNER/REPO --json visibility,isPrivate,forkCount,pushedAt
```

## Redaction term configuration

Personal red-flag terms (former employers, correspondents, private project names) live in **configuration**, not session memory -- a fresh subagent with no operator context must still find them. Terms resolve from CLAUDE.md YAML frontmatter at any scope, plus a 12-factor env override:

```yaml
---
public_readiness:
  redaction_terms:
    - "some-term"                 # flag-only: reviewed wherever found
    - "old-string==>replacement"  # mapping form: feeds git-filter-repo --replace-text directly
  redaction_terms_file: ~/.claude/public-readiness-terms.txt   # one term/mapping per line, # comments
---
```

Resolution order (first -> last, **UNION not override** -- terms are a denylist, so every scope contributes):

1. `PUBLIC_READINESS_TERMS_FILE` env var (points at a terms file)
2. Global `~/.claude/CLAUDE.md` frontmatter -- where personal terms belong
3. Parent-scope CLAUDE.md files between home and the repo (org-wide terms, e.g. private sister-repo names)
4. The audited repo's own CLAUDE.md -- **ONLY for non-sensitive repo-specific strings**: project-scope terms are visible in the very repo being published

Resolve the list with the helper (prints one term per line; `--json` adds source scope and mapping info; empty output = fall back to generic scans only):

```bash
uv run "${CLAUDE_PLUGIN_ROOT}/scripts/resolve-redaction-terms.py" [--json]
```

**The term list itself is radioactive.** It must NEVER appear in the audited repo, in any project-scope CLAUDE.md of a repo being prepared for publication (self-leak), or in any plan, commit message, or test fixture. Real terms belong in the operator's global `~/.claude/` scope only. Test fixtures use obviously fake terms (`acme-corp`, `dr-fictional`).

## Step 1: Leak scan (the blocker)

**First resolve the configured redaction terms** (section above) and run them as an additional grep pass over the working tree, all history, and commit messages -- alongside, not replacing, the generic credential/topology greps below.

Scan **both the working tree and history**. Sort findings by category; only real credentials are "rotate now", the rest are "scrub before public".

| Category | What to grep for | Severity |
|----------|------------------|----------|
| Credentials | `api[_-]?key`, `secret`, `token`, `password`, `BEGIN ... PRIVATE KEY`, long base64/hex literals | CRITICAL + rotate |
| Network topology | internal/VPN IPs (e.g. Tailscale `100.x`), `:30000`-range NodePorts | CRITICAL |
| Internal domains | `*.internal.*`, `*.lab.*`, private DNS names | CRITICAL |
| Private paths/repos | `$HOME/...` absolute paths, names of private sister repos | HIGH |
| Personal identifiers | real names, nicknames, emails baked into agent/config files | MEDIUM |

```bash
# Working tree (tracked files only):
git grep -nIE "(api[_-]?key|secret|token|password|BEGIN .*PRIVATE KEY)" -- .
git grep -n "100\.[0-9]" -- .                 # adjust to your internal ranges
git grep -ni "internal\.\|\.lab\.\|<private-repo-name>" -- .

# History + how many commits each leak touches:
for s in "<LEAK_STRING>" "<ANOTHER>"; do
  printf "%-30s %s commits\n" "$s" "$(git log --oneline -S"$s" --all | wc -l)"
done
# Commit MESSAGES too (replace-text only fixes file content):
git log --all --format='%H %s%n%b' | grep -in "<LEAK_STRING>"
```

Fix the working tree first (replace each leak with a placeholder like `<INTERNAL_IP>`, `<your-infra-repo>`). Delete environment-specific hooks/scripts that only work on the author's machine -- they leak paths and are dead weight for everyone else. Then proceed to the history scrub (Step 5) if any leak appeared in a past commit.

## Step 2: License

- A repo with **no LICENSE file is all-rights-reserved** by default -- nobody may legally use it. GitHub shows "No license".
- If the repo has a license, keep it. If it has none, the owner chooses: ask, and do not pick one for them. The two common permissive ones: MIT is short and has no patent grant; Apache-2.0 adds an explicit patent grant and attribution terms.
- Fix the README's license section to match -- a section saying "Private / internal use" actively contradicts an open-source release.
- If the project vendors third-party code, add attribution (NOTICES) for it.

## Step 3: OSS health

Check the community standards. For each: is it there, and is it more than a stub?

- `LICENSE` (Step 2), `README` (what it is, install, quick start, license, contributing link)
- `CONTRIBUTING.md` (how to set up, test and submit a change), `CODE_OF_CONDUCT.md`, `SECURITY.md` (how to report a vulnerability in private), issue + PR templates
- A changelog, if the repo makes releases
- `.gitignore` keeps secrets, `.env`, agent dirs, and build artifacts out
- **CI actually runs the tests** -- a workflow that builds but never runs `pytest`/`jest` is a promise with no enforcement
- No internal-only directories committed without explanation

## Step 4: Doc accuracy

Stale docs read as careless in a showcase. Cross-check every count and claim against reality:

```bash
# Example: does the README's agent count match the filesystem?
find agents -name '*.md' | wc -l
git grep -n "[0-9]\+ specialized\|[0-9]\+ agents" -- README.md CLAUDE.md
```

Verify described structure, commands, and skills exist; verify any "discovers X via Y" architecture claim is actually true.

## Step 5: History scrub (use git-filter-repo, NOT filter-branch)

`git filter-branch` is deprecated and footgun-prone. Use `git-filter-repo` (`uvx git-filter-repo` or `pipx install git-filter-repo`).

```bash
# 1. Commit the working-tree fixes first (filter-repo needs a clean tree).
# 2. Write a replacement map (one per line, old==>new):
cat > /tmp/redactions.txt <<'EOF'
100.101.102.103==><INTERNAL_IP>
internal.example.com==><your-internal-domain>
chairman-jane==>on-call-human
EOF
# Put the most-specific strings first (auth.host before host).
# Any configured redaction term in old==>new mapping form goes straight into this file.
# Terms WITHOUT a mapping default to flag-for-human-review, not auto-redact -- a term
# like a former employer's name may need judgment (anonymize vs delete the file).

# 3. Rewrite ALL commits + tags:
git filter-repo --replace-text /tmp/redactions.txt --force

# 4. filter-repo strips remotes by design -- re-add them:
git remote add origin <url>            # restore any dual-push config too

# 5. Verify zero hits remain, then force-push:
for s in "<LEAK_STRING>"; do git log --oneline -S"$s" --all | wc -l; done   # expect 0
git push origin main --force
git push origin --tags --force

# 6. Delete stale remote branches -- they still carry pre-rewrite history:
git ls-remote --heads origin                 # list what exists
git push origin --delete <stale-branch> ...
```

`--replace-text` rewrites file **content**, not commit messages -- if a leak is in a message, also pass a `--message-callback` or amend. After rewriting, every SHA changes; this breaks anyone who cloned, which is exactly why you do it while the repo is still private.

## Output: prioritized report

Lead with the verdict (publishable / not), then a severity-sorted table:

- **CRITICAL** -- leaks (rotate any real credential), no LICENSE: blocks publication
- **HIGH** -- missing community files, CI not running tests, stale "private" framing
- **MEDIUM/LOW** -- doc count drift, missing badges, polish

End with the single next action, not a survey of options.

## Common mistakes

- Scrubbing `HEAD` and calling it done -- the leak is still in history (the Iron Law).
- Using `git filter-branch` -- deprecated; use `git-filter-repo`.
- Forgetting tags and stale feature branches -- they preserve the old leaked commits after `main` is rewritten.
- Treating a topology leak as "just delete it" but a real credential the same way -- credentials that ever shipped must be **rotated**, not just removed.
- Genericizing an environment-specific hook instead of deleting it -- if it only runs on the author's machine, it is noise everywhere else.
