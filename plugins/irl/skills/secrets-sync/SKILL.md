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

Execute a secrets lifecycle operation: sync, rotation check, health report, or service provisioning.

## Triggers

This skill runs only when the user types `/secrets-sync` (see Usage for the forms). Claude cannot start it on its own, because it writes to Ansible Vault and Kubernetes.

## Who does the work

If the separate `agency` plugin is enabled, hand the operation to its **Entropy** agent (`agency:engineering:entropy`). Otherwise do the steps below yourself, with these rules:

- `bw-sync.sh` finds the Bitwarden session itself; do not look for it yourself. If it reports no valid session, stop and say that the vault is locked.
- The health score is the percentage of managed secrets within their rotation policy.
- Never write a plaintext secret to disk.

## Requirement: `bw-sync.sh`

The plugin does not ship `bw-sync.sh`. It comes from your own infrastructure repository. Before anything else, find it there; if it is missing, say so and stop.

## Usage

### /secrets-sync

Run a full health check and sync to all targets.

```
/secrets-sync
```

Steps:
1. Run `bw-sync.sh --check-rotation`; it also shows whether there is a valid session
2. Report current health score and rotation status
3. Run `bw-sync.sh --target both` (dry-run first, then apply on confirmation)
4. Record the sync timestamp and result in `~/.claude/memory/entropy.md`

### /secrets-sync check

Audit rotation compliance without syncing. No writes to any target.

```
/secrets-sync check
```

Steps:
1. Run `bw-sync.sh --check-rotation`
2. Report health score, overdue count, and approaching-window warnings
3. List any anomalies (orphans, unknown-age secrets, policy violations)

### /secrets-sync rotate <service>

Trigger a rotation check and re-sync for a specific service.

```
/secrets-sync rotate infra
/secrets-sync rotate app
```

Steps:
1. Look up all secrets tagged for the specified service in Bitwarden
2. Check each against its rotation policy
3. Report which secrets are overdue and by how many days
4. Re-sync the service's secrets to all targets after confirmation

### /secrets-sync provision <service>

Provision all required secrets for a service to all configured targets.

```
/secrets-sync provision scanbridge
/secrets-sync provision dark-matter
```

Steps:
1. Look up the service's expected secret manifest in Bitwarden
2. Run `bw-sync.sh --target both` scoped to the service
3. Verify the provisioned set matches the expected manifest
4. Report provisioned secrets by name (never by value) and confirm target state

## Output Expectations

The output is terse by design:
- A one-line status header (vault connection, health score)
- A numbered list of anomalies if any exist
- A confirmation line when a sync or provision completes cleanly

If the health score is below 90%, a warning comes before any other output.

## Iron Law

This skill never displays secret values. Names, targets, and timestamps only. If you need to view a secret value, use the Bitwarden CLI directly with appropriate session authentication.
