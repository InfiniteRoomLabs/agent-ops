---
name: secrets-sync
description: "Sync secrets from Bitwarden to Ansible Vault and Kubernetes"
disable-model-invocation: true
tags:
  function: [engineering, operations]
  scenario: [secrets-management, infrastructure-automation, security-compliance]
  custom: [bitwarden, rotation-policy, ansible-vault, kubernetes-secrets]
---

# Secrets Sync

Run a secrets lifecycle operation: sync, rotation check, or service provisioning. The **Entropy** agent (`irl:engineering:entropy`) does the work and holds the procedures and the rules. This skill only says which forms there are and how to hand them over.

It runs only when the user types `/secrets-sync`. Claude cannot start it on its own, because it writes to Ansible Vault and Kubernetes.

## Forms

| The user types | Operation | Writes |
|---|---|---|
| `/secrets-sync` | Full health check, then sync everything to all targets | after confirmation |
| `/secrets-sync check` | Rotation and drift report | nothing |
| `/secrets-sync rotate <service>` | Rotation report for one service, then sync it again | after confirmation |
| `/secrets-sync provision <service>` | Bring all secrets a service needs to all targets | after confirmation |

For anything else after the command, show this table and stop.

## Handing over

1. Start one `irl:engineering:entropy` agent. Its brief is the operation, the service if there is one, and the path of the infrastructure repository if you know it. Do not run `bw`, `bw-sync.sh` or `ansible-vault` yourself.
2. Show the user its report as it is. It is terse on purpose.
3. For an operation that writes, the agent stops after the dry run, because it cannot ask the user. Ask the user yourself. After a yes, send the same agent the message "confirmed: <operation>", and show its second report. Without a clear yes, stop there.
