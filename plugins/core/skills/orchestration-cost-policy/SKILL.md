---
name: orchestration-cost-policy
description: "Use when deciding HOW to execute non-trivial work: which orchestration mechanism (inline, subagent fan-out, workflow) and which model tier per task. Applies before dispatching agents, spawning workflows, or doing large work in the main loop. The rule: maximize results per token, weighting model effectiveness against cost for the specific task."
tags:
  function: [engineering, operations, executive]
  scenario: [multi-agent-orchestration, model-selection, task-dispatch]
  custom: [cost-efficiency, token-budget]
---

# Orchestration Cost Policy

One rule, globally: **pick the mechanism and model tier that produce the best results for the fewest tokens, evaluated per task as (model effectiveness for this task) vs (token cost).** No loyalty to any tool.

A process the user chose, with its own review gate or model table, takes precedence over everything below; this policy fills the gaps it leaves.

## Model tier selection

| Task shape | Tier | Effort |
|---|---|---|
| Judgment-heavy: contract/API semantics, state machines, architecture, gnarly merges, security-sensitive code, establishing a pattern others copy | Opus (or the session's top model) | high or above |
| Pattern-following: CRUD against an established exemplar, porting per a written work order, test scaffolding, docs, mechanical refactors | Sonnet | medium |
| Pure-mechanical sweeps: renames, inventory/grep summarization, format fixes at scale | Haiku | low |

Choose effort as well as the model. A subagent on a model other than the session's does not take the session's effort level, so unless something else sets it, it runs at that model's default (`medium` on current models). Set it with `effort` on the Agent call (Claude Code 2.1.292 or later, not for forks) or in the agent definition.

`Explore` runs on the session's own model (under Fable, on Opus or Fable depending on how you connect), so pass `model:` when you use it for a cheap sweep.

When unsure between two tiers, ask: "would the cheaper model's failure be caught by an existing gate (tests, lint, drift check)?" If yes, go cheaper -- the gate converts quality risk into a cheap retry.

## Mechanism selection

- **Inline (main loop)**: small known edits, adjudication, merges requiring judgment. Never burn main-loop context on bulk file reading a subagent could summarize.
- **Subagent fan-out (Agent tool)**: iteration count known and small; each unit independently verifiable; parallelize only when writers touch disjoint files (or use worktrees + planned merges).
- **Fork** (`subagent_type: "fork"`): side work that needs what this conversation already knows. A fork inherits the history, system prompt, tools and model, so it reuses the prompt cache and costs less than a fresh subagent that would need the same context. It runs on the parent's model, so it is never a cheaper tier.
- **Workflow**: unknown-size work discovered as you go (loop-until-dry), or when deterministic control flow over many stages saves repeated main-loop reasoning. Do not use it to automate a loop whose expensive step is human/orchestrator judgment -- the script only automates the cheap part.

## Token hygiene (all mechanisms)

- Brief agents with pointers to files + a written work order, not pasted bulk content -- unless the content is small and saves the agent a discovery pass.
- Do not re-read or re-verify what a subagent already verified under a gate; spot-check the gate instead.
- Batch verification into single commands; batch independent tool calls into one message.
- Prefer existing gates (tests, lint, CI checks, drift ledgers) over reviewer agents for mechanical correctness; spend reviewer agents on semantics only.

## Escalation

If best-results and cheapest genuinely conflict (quality bar not reachable at the affordable tier), surface the tradeoff to the user with a recommendation instead of silently picking either.
