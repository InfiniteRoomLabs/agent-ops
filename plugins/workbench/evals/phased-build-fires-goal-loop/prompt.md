---
description: A request to set up a phased build starts the goal loop skill
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill]
---

I want to build a small command-line tool that tidies up log files, and I want it built in phases: each phase goes through review before it is merged, and I start one phase at a time with /goal. Set that up for me.
