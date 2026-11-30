# Moving an existing beads database to the homelab service

The init script refuses a project that already has a `.beads/` pointing somewhere else, because a fresh init there would abandon its issues. Moving the data is a server-side restore, done once per database, through the infra repository. It is an infrastructure change, so it lands by pull request there, not ad hoc.

1. On the machine that holds the data, take a full-history Dolt backup of the database (`CALL DOLT_BACKUP('sync-url', 'file:///<dir>/<database>')` from a session on that server). Embedded mode: start `dolt sql-server` in `.beads/dolt` first.
2. Copy that directory to the instance's backup volume on the homelab, at `/backups/<database>`.
3. In the infra repo, add the database to `irl_dolt_instances` -> `beads` -> `databases` with `restoreFrom: "file:///backups/<database>"`, and apply by that repo's process. The provisioning job restores it; `dolt_hashof_db()` must match the source.
4. Stop the old local server so nothing writes to it.
5. In the project: move the old `.beads/` directory aside (outside the repo), then run `/initialize-project-in-irl-beads --database <database>`. The report says `ATTACHED` with the issue count; confirm it matches the source.

Full procedure and restore details: the infra repository, `ansible/docs/sops/provision-dolt-instance.md`.
