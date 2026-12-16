# ptest — self-hosted AI pentest stacks

Two independent Docker Compose stacks for autonomous, LLM-driven penetration testing, both running on Featherless.ai (`deepseek-ai/DeepSeek-V4.1-Flash`). Run each one from its own directory. They share nothing, so you can run both at once.

| Dir | Tool | Version | Console |
|---|---|---|---|
| [`cairn/`](cairn/) | [Cairn](https://github.com/oritera/Cairn), an AI state-space search engine | v0.2.1 (built from git tag) | <http://127.0.0.1:8000> |
| [`artex/`](artex/) | [ARTEX](https://github.com/BaaRai/ARTEX), an AI autonomous pentest system with an evidence-backed findings UI | v0.7.1 (GHCR images, digest-pinned) | <http://127.0.0.1:8787> |

Only point them at systems you're authorised to test.

## Layout

```
ptest2/
├── README.md                  # this file
├── cairn/
│   ├── docker-compose.yml     # cairn-server + cairn-dispatcher
│   ├── dispatch.yaml          # gitignored: worker/LLM config incl. API key
│   ├── dispatch.yaml.example  # committed template
│   ├── docs/usage.md          # workflows, persistence, worker inspection
│   ├── data/cairn/            # gitignored: server state
│   └── tests/                 # assessment notes and evidence
└── artex/
    ├── README.md              # full guide: components, backup, upgrade, troubleshooting
    ├── docker-compose.yml     # postgres, artex, artex-runner (+ pull-only worker/egress-proxy)
    ├── .sops.yaml             # age recipients for secrets/
    ├── secrets/artex.enc.env      # sops-encrypted env (committed)
    ├── .env                   # gitignored: decrypted copy Compose reads
    ├── .env.example
    └── pgdata/ data/ keys/    # gitignored: runtime state, created on first start
```

Each stack has its own `.gitignore`. There's no root `.gitignore`.

Compose project names come from the directory names (`cairn`, `artex`).

## Cairn

| Service | Image | Port | Persistence |
|---|---|---|---|
| `cairn-server` | built from `oritera/Cairn#v0.2.1` | 8000 | `cairn/data/cairn` |
| `cairn-dispatcher` | same build, shares the `cairn-app` image | none | Docker socket, `cairn/dispatch.yaml` |

No prebuilt server image is published, so both services build from the pinned git tag. The dispatcher starts one worker container per project from `ghcr.io/oritera/cairn-worker-container`. That image is pinned by digest in `dispatch.yaml` because GHCR only publishes `:latest` for it. The worker is Kali-based and also has the `codex` and `claude-code` CLIs; switch the worker `type` to use one of those instead.

```sh
cd cairn
docker compose build --pull   # first build
docker compose up -d
curl localhost:8000/projects
```

See [`cairn/docs/usage.md`](cairn/docs/usage.md) for details.

**LLM:** `dispatch.yaml` defines one `pi` worker on Featherless (OpenAI-compatible, `/v1` base URL). The key comes from `renako/secrets/hermes.env` (`FEATHERLESS_API_KEY`, sops). To refresh it:

```sh
SOPS_AGE_KEY_FILE=/home/aleks/data/keys/impersonate-age.txt \
  sops -d --extract '["FEATHERLESS_API_KEY"]' \
  /home/aleks/data/projects/personal/repos/renako/secrets/hermes.env > /tmp/opencode/fkey
# paste into cairn/dispatch.yaml (PI_API_KEY), then rm /tmp/opencode/fkey
```

`dispatch.yaml` used to be tracked in Git history and must not be committed again. If the repo was pushed with that history, rotate the Featherless key and purge the file from history before sharing the repo.

**Updating:** check `gh release view -R oritera/Cairn`, change `#v<tag>` in both `build.context` entries, then run `docker compose build --pull && docker compose up -d`.

## ARTEX

The `artex` service runs the console, API, agents and recording proxy (8787/8788). It talks to `postgres`, and to `artex-runner` over an internal network authenticated by `ARTEX_RUNNER_TOKEN`. The runner is the only service with docker.sock, and it starts a disposable worker plus an egress proxy for each task. See [`artex/README.md`](artex/README.md) for the full guide.

```sh
cd artex
isops decrypt secrets/artex.enc.env > .env && chmod 600 .env
mkdir -p pgdata data/tasks data/egress-audit keys
docker compose --profile build-only pull
# worker + egress-proxy aren't started by compose, so pull them explicitly too, or
# the first task 404s (see artex/README.md troubleshooting):
docker pull ghcr.io/baarai/artex-worker:0.7.1
docker pull ghcr.io/baarai/artex-egress-proxy:0.7.1
docker compose up -d
docker compose logs artex | grep -i "setup token"   # first-run claim at :8787
```

**Secrets:** `secrets/artex.enc.env` holds the Postgres password, runner token, `ARTEX_SECRET_KEY` and the Featherless key (`OPENAI_API_KEY`, with `ARTEX_LLM_PROVIDER=openai`). Edit it with `isops edit secrets/artex.enc.env`, then re-decrypt it to `.env`. `isops` (from `nixos/impersonate/default.sh`) uses the impersonate key and `.sops.yaml`, which matches `secrets/*.enc.*` and has the same recipients. Without `isops`, use `SOPS_AGE_KEY_FILE=/home/aleks/data/keys/impersonate-age.txt sops edit secrets/artex.enc.env`; plain `sops` alone has no key and fails.

**Back up** `artex/pgdata` (or a `pg_dump`) and `artex/data`. `keys/` holds `jwt.key`; the DB encryption key is already in the encrypted env.

## Known issues

- `cairn/tests/church/result1/mikrotik-evidence/keys/cairn-assessment-2026-12-10` is an SSH private key committed to Git. Rotate it and remove it from history (or sops-encrypt it) before pushing anywhere.
- DeepSeek-V4-Flash on Featherless can return empty `{}` tool arguments in long contexts (see `renako/docs/models/README.md`). If agents stall, try `zai-org/GLM-5.3-Flash`.
