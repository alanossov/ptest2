# ARTEX — standalone Docker Compose

[ARTEX](https://github.com/BaaRai/ARTEX) (AGPL-3.0, Go + Next.js) is a self-hosted **AI autonomous penetration-testing system**. You give it a target scope and goals. LLM agents plan, run tools (nmap, http, bash, …) inside per-task sandbox containers, record all traffic, and produce findings backed by evidence.

This folder runs **v0.7.1** from the published GHCR images. You don't need a repo checkout. All state lives in local directories next to this file.

> Only point it at systems you're authorised to test.

## Components

```
browser ──► artex :8787 (console/API) ──┬─► postgres (pgdata)
            artex :8788 (recording MITM)│
                                        └─► artex-runner ──docker.sock──► per task:
                                            (internal runner-net)          artex-worker + artex-egress-proxy
                                                                           on network artex-task-<id>
```

| Service | Image | Role |
|---|---|---|
| `postgres` | `postgres:16-alpine` | Holds all state: the asset graph (companies, scope, assets), the exploration graph (intents, activity, coverage), findings, users, and encrypted secrets. The schema and migrations are applied automatically on every start. |
| `artex` | `ghcr.io/baarai/artex` | The panel. One Go binary with the embedded web UI, HTTP API, task orchestrator, LLM agents (goals → planner → workers → retester), approval gate (intercept), and recording proxy (`:8788`). It holds the DB credentials, LLM keys, and JWT/secret keys. It never touches docker.sock. |
| `artex-runner` | `ghcr.io/baarai/artex-runner` | The only service with `/var/run/docker.sock`. It reaches the panel only over the internal `runner-net`, and the panel must present `ARTEX_RUNNER_TOKEN`. It creates and destroys the per-task containers. |
| `artex-worker` | `ghcr.io/baarai/artex-worker` | Disposable per-task container where agent commands and tools actually run. Compose never starts it; it's listed only so the image gets pulled. |
| `artex-egress-proxy` | `ghcr.io/baarai/artex-egress-proxy` | Per-task proxy, the worker's only route out. It enforces the scope and writes the egress audit. Also pull-only. |

Networks:
- `runner-net`: internal, no internet. Connects panel ↔ runner.
- `artex-egress-net`: bridge the egress proxies use to reach out.
- `artex-task-<id>`: created per task by the runner.

Optional upstream overlays that aren't included here: Ghidra sidecar (`docker-compose.ghidra.yml`), host firewall egress-guard (`docker-compose.egress.yml`, Linux, NET_ADMIN), SELinux `:Z` labels, and Docker Desktop named volumes. The Helm chart is in `deploy/helm`.

## Local state

| Path | Contents | Back up? |
|---|---|---|
| `./pgdata/` | PostgreSQL cluster | yes (prefer `pg_dump`, below) |
| `./data/` | task workspaces (`data/tasks`), transcripts, traffic/evidence archives, egress audit (`data/egress-audit`) | yes |
| `./keys/` | `jwt.key`, `secret.key` | **yes, critical**: a DB dump can't restore the encrypted secrets without `secret.key` (unless you set `ARTEX_SECRET_KEY`) |
| `.env` | passwords and tokens | yes, keep private |

On first start, `artex` runs as root and `chown`/`chmod`s `./data` and `./keys` so the unprivileged agent user (uid 10001) can't write to them. That's why these paths must be on a native Linux filesystem (ext4, xfs, btrfs…), not NTFS/9p/SMB. Docker Desktop on macOS/Windows breaks this: use upstream's `docker-compose.desktop.yml` approach (named volumes).

## Requirements

- Docker Engine 24+ with Compose v2. Rootless Podman isn't supported because the runner needs `/var/run/docker.sock`.
- Free ports: `8787` and `8788` on 127.0.0.1.
- An Anthropic or OpenAI-compatible API key. You can also set it later in the UI. Local models work through `ARTEX_LLM_BASE_URL` plus `ARTEX_LLM_PRIVATE_ENDPOINTS`.

## Secrets (sops)

`secrets/artex.enc.env` is the sops/age-encrypted source of truth and is safe to commit. Any one of the recipients in `.sops.yaml` can decrypt it. `.env` is the plaintext copy Compose reads. It's gitignored and can be regenerated at any time:

```bash
isops decrypt secrets/artex.enc.env > .env && chmod 600 .env   # materialise
isops edit secrets/artex.enc.env                                 # edit, then re-run the line above
# without isops: SOPS_AGE_KEY_FILE=/home/aleks/data/keys/impersonate-age.txt sops ...
```

`ARTEX_SECRET_KEY` is set in there, so the DB encryption key is backed up (encrypted) in git rather than only in `./keys/secret.key`.

**`ARTEX_RUNNER_TOKEN`**: a shared bearer secret between `artex` and `artex-runner`. The runner controls Docker (effectively root on the host), so it refuses to start without the token and rejects any API call (start a worker, exec a command, tear down) that doesn't send `Authorization: Bearer <token>`. If something else reaches `runner-net` (for example a compromised container), it still can't drive Docker. It's internal only: you never type it anywhere. Rotate it by changing the value and running `docker compose up -d`.

**LLM**: Featherless via the OpenAI-compatible format (`ARTEX_LLM_PROVIDER=openai`, `ARTEX_LLM_BASE_URL=https://api.featherless.ai/v1`, key in `OPENAI_API_KEY`). ARTEX doesn't name a recommended model; its built-in default is Claude Opus. What matters is reliable tool calling over long contexts. You can add more profiles and rotate workers between them in **System → LLM**.

## Setup

```bash
mkdir -p pgdata data/tasks data/egress-audit keys
docker compose --profile build-only pull   # all 5 images, incl. worker + egress proxy
# The worker + egress-proxy are only used by the runner (not started by compose), so a
# plain `docker compose pull` skips them and the first task fails with a 404 (see below).
# Pull them explicitly to be safe:
docker pull ghcr.io/baarai/artex-worker:0.7.1
docker pull ghcr.io/baarai/artex-egress-proxy:0.7.1
docker compose up -d
docker compose ps                          # postgres, artex-runner, artex -> healthy/running
curl -sS http://127.0.0.1:8787/api/health  # {"ok":true}
docker compose logs artex | grep -i "setup token"
```

Open <http://localhost:8787>, paste the setup token, and choose the console password. Configure the LLM under **System → LLM** if you didn't set it in `.env`.

Remote access: use `ssh -L 8787:127.0.0.1:8787 user@host`, or set `ARTEX_BIND_ADDR=0.0.0.0` and only expose it behind a firewall or reverse proxy (and set `ARTEX_TRUSTED_PROXIES`).

## Everyday commands

```bash
docker compose logs -f artex artex-runner
docker compose restart artex
docker compose down             # stop; state stays in ./pgdata ./data ./keys
docker ps --filter name=artex   # running per-task worker/proxy containers
```

## Backup / restore

```bash
# backup
docker compose exec -T postgres pg_dump -U artex artex | gzip > artex-db-$(date +%F).sql.gz
tar czf artex-files-$(date +%F).tgz data keys .env

# restore DB into a fresh stack (keys/ must be the matching ones)
gunzip -c artex-db-YYYY-MM-DD.sql.gz | docker compose exec -T postgres psql -U artex -d artex
```

## Upgrading (pins)

Images are pinned as `tag@sha256:digest` (postgres, artex, artex-runner). The worker and proxy are pinned by tag only, because the runner resolves them by name from the local image store. To upgrade:

1. Check the [release notes / CHANGELOG](https://github.com/BaaRai/ARTEX/releases) and back up first.
2. Replace `0.7.1` with the new version everywhere in `docker-compose.yml` (5 images + 2 runner env vars). Update the digests too, or drop the `@sha256:` part. To get a digest:
   `docker buildx imagetools inspect ghcr.io/baarai/artex:<ver> | grep Digest`
3. Diff upstream `docker-compose.ghcr.yml` at the new tag for new or renamed env vars.
4. Run `docker compose --profile build-only pull && docker compose up -d`. DB migrations run automatically.

Don't bump `postgres:16` to a new major without a dump/restore.

## Troubleshooting

- **`artex` restart loop with `self-test failed`**: `./data` or `./keys` is on a filesystem that ignores ownership. See "Local state" above.
- **Task pauses with `No such image: ghcr.io/baarai/artex-worker:0.7.1` (or `...-egress-proxy`)** in `docker compose logs artex-runner`: the per-task images aren't in the host Docker store, so the runner can't start a worker, and ARTEX pauses the whole task (which cancels any in-flight worker runs — they show as `paused_by_orchestrator` / `context canceled`, not a model or rate-limit error). Fix: `docker pull ghcr.io/baarai/artex-worker:0.7.1 && docker pull ghcr.io/baarai/artex-egress-proxy:0.7.1`, then resume the task in the UI. The runner reads the image store fresh each time, so no restart is needed. Note the digest-pinned `artex`/`artex-runner` images show `<none>` for their tag in `docker images` — that's expected.
- **Tasks fail to start a worker (other reasons)**: `docker compose logs artex-runner`. If the runner can't map host paths, set `ARTEX_HOST_WORKSPACE_ROOT` / `ARTEX_HOST_AUDIT_ROOT` to the absolute paths of `./data/tasks` / `./data/egress-audit`.
- **Featherless 429 / throttling under load**: each worker is a separate LLM request (4 Featherless concurrency units each). Lower **System → Settings → "work agents per task"** (default 3) to 2 or 1. This is a UI setting, not an env var.
- **Changed `POSTGRES_PASSWORD` after the first start**: it has no effect on an existing `./pgdata`. Change it in the DB with `ALTER USER artex PASSWORD '...'`, or wipe `./pgdata`.
- **Lost the setup token**: `docker compose logs artex | grep -i "setup token"`. It's only needed before the first account is created.

Upstream docs: `INSTALL.md`, `docs/ARCHITECTURE.md`, `docs/OPS.md`, `docs/SANDBOX.md`, `docs/local-models.md`.
