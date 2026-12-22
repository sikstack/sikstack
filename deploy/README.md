# How a production deploy works

<https://sikstack.com> runs on one server, from a checkout of this repository, as the containers of `compose.prod.yml`. A push never deploys: the **Production Deploy** workflow (`.github/workflows/deploy-production.yml`) is started by hand, from `main`.

## What a deploy does

1. `deploy_probe.py` starts on the runner and keeps asking every public surface until the deploy ends. One wrong answer fails the run.
2. `github-actions-production-deploy.sh` copies the other two scripts to the server over ssh and runs them there, so the steps that run are always the deployed commit's.
3. `oracle-production-deploy-remote.sh` runs `deploy.sh` and keeps its whole output on the server.
4. `deploy.sh` checks what the server must provide, moves the checkout to the tip of `origin/main` (a fetch without credentials, then a fast-forward), builds the images, applies the database migrations and rolls the services one at a time. A new copy starts out of the edge's reach, passes its own health check, and only then takes over from the old one. The script's header says each step in full.
5. The workflow asks the public site for its health page, its front page and its MCP endpoints.

**There is no rollback.** A new copy that fails its check is removed and the old one keeps serving. The fix is a new commit on `main` and another deploy.

**A run is public, and it shows step lines only:** never the server's address or login, nor the output of a build, a migration or a service. Those stay on the server, in the folder a run names. Any line these scripts print that starts with `[deploy]`, `[reconcile]` or `[oracle-production-deploy]` is published, so put nothing private in one (`tests/test_deploy_output.py`).

## What it needs

- **On GitHub**, secrets of the `production` environment, which only `main` may use: `ORACLE_SSH_HOST`, `ORACLE_SSH_USER`, `ORACLE_SSH_PRIVATE_KEY`, `ORACLE_SSH_KNOWN_HOSTS`, and `ORACLE_SSH_PASSPHRASE` for a key that has one.
- **On the server**, Docker with Compose v2, bash 4, a checkout whose `origin` is this repository's https address, an nginx (the edge) on a Docker network of its own, and a `.env` beside `compose.prod.yml`. That file names every setting in its comments. `EDGE_NETWORK`, the edge's network, has no default.

A missing piece stops the deploy with one line that names it, before anything changes.

## The edge

The `*.conf` files here are the edge's nginx sites: `sikstack.conf` serves the platform, `sikstack-page.conf` the design builds, and the others only redirect old addresses. Each file's header holds its rules. A deploy never installs them.

## The migration rule

Migrations run before the services are switched, so for a while the old code serves on the new schema. A revision therefore only **expands**: new tables, nullable columns, columns with a server default, new indexes, backfills. A **contract** step (dropping or renaming a column or a table, a NOT NULL column without a server default, making a column NOT NULL) goes in a later revision, deployed once no running code uses what it removes:

1. deploy N adds the new shape and the code that writes both, or reads the new one;
2. deploy N+1 drops the old shape.

`tests/test_migration_rule.py` reads each revision's `upgrade()` and fails on a contract step that does not name its exception. A step that is safe anyway says why on the line above the call, or on one of its lines:

```python
# migration-rule: no released code reads projects.legacy since 0040
op.drop_column("projects", "legacy")
```

## Postgres and the backups

A deploy never restarts Postgres. When its service changed in `compose.prod.yml`, the deploy says so, and the change waits until someone recreates it.

The `backup` service writes a database dump and an archive of the content every night and keeps the newest 7 (`backup.sh`). `backup-pull.sh` copies them to another machine and keeps 30.
