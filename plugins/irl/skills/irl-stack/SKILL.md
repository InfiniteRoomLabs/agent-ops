---
name: irl-stack
description: Facts about the Infinite Room Labs homelab. Use when a task there needs its Kubernetes namespace, dashboards, logs, databases, auth, storage, secrets flow, Vault unsealing or domains.
tags:
  function: [engineering, operations]
  scenario: [infrastructure, debugging, incident-response, integrations]
  custom: [homelab, k3s, reference]
---

# IRL stack

What runs on the homelab and where. A value in `<...>` is private: take it from `<your-infra-repo>/`, and never write it into a public repository. The homelab access guide and the monitoring docs are there too.

Most agents you dispatch cannot load a skill. Copy the facts they need into their brief.

## Cluster

k3s. All services run in the namespace `irl`: `kubectl -n irl ...`, `helm ... -n irl`, `{namespace="irl"}` in queries.

| Service | Where | For |
|---|---|---|
| Grafana | `http://<HOMELAB_IP>:30001` | Dashboards. Logs too: Loki is one of its data sources |
| Prometheus | `http://<HOMELAB_IP>:30090` | Metrics and PromQL |
| Alertmanager | `http://<HOMELAB_IP>:30093` | Firing alerts: `curl -s http://<HOMELAB_IP>:30093/api/v2/alerts` |
| PostgreSQL | CloudNativePG operator, NodePort 30432 or `kubectl port-forward` | Databases. Connection details are in Kubernetes Secrets |
| Valkey | in the cluster | Cache and light message queues (Redis-compatible) |
| Garage | `<your-s3-endpoint>` | Object storage over the S3 API: uploads, media, backups |
| Authentik | `<your-auth-provider>` | Login for all applications, over OIDC |
| PostHog | self-hosted | Analytics; the data stays internal |
| Vault | pod `vault-0` | Seals itself again on every restart |

## Unsealing Vault

Three of the five keys are needed. They are in Bitwarden under `IRL/Services/Vault`. Run this three times, each with another key, then check the status:

```bash
kubectl exec -n irl vault-0 -- vault operator unseal <key>
kubectl exec -n irl vault-0 -- vault status
```

## Secrets

Bitwarden is the source of truth, with one folder per service under `IRL/Services/`. `<your-infra-repo>/scripts/bw-sync.sh` copies from there to Kubernetes Secrets and Ansible Vault, and deployed services read the Kubernetes Secrets. A new credential goes into Bitwarden first. Syncing and rotation are the work of the `irl:engineering:entropy` agent; the user starts it with `/secrets-sync`.

## Domains

- **Dev:** `infiniteroomlabs.net`, `infiniteroomlabs.dev`
- **Prod:** `<your-domain.com>`, `<your-domain.cloud>`
- Zone IDs are Terraform outputs of `<your-infra-repo>/terraform/environments/{env}/cloudflare/zones/`.
