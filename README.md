# ptest — Cairn stack

Docker Compose base for [Cairn](https://github.com/oritera/Cairn) (AI state-space search engine, validated on autonomous pentesting), pinned to upstream **v0.2.1**.

## Services

| Service | Image | Port | Persistence |
|---|---|---|---|
| `cairn-server` | built from `oritera/Cairn#v0.2.1` | 8000 | `./data/cairn` |
| `cairn-dispatcher` | same build, shares `cairn-app` image | none | Docker socket, `./dispatch.yaml` |

No prebuilt server image is published, so both services build from the pinned git tag (`docker compose build`). The dispatcher starts worker containers (one per project) from `ghcr.io/oritera/cairn-worker-container`, pinned by digest in `dispatch.yaml` — GHCR only publishes `:latest` for it.

## Usage

```sh
docker compose build --pull   # first build
docker compose up -d
curl localhost:8000/projects
```

See [`docs/usage.md`](docs/usage.md) for persistence, web/API workflows, worker inspection, and recommended commands for scoped website assessments.

## Workers / LLM

`dispatch.yaml` (gitignored — holds the real API key) drives the dispatcher. It defines one `pi` worker on Featherless.ai (`deepseek-ai/DeepSeek-V4.1-Flash`, OpenAI-compatible, `/v1` base URL). The key comes from `renako/secrets/hermes.env` (`FEATHERLESS_API_KEY`, sops — decrypt with the impersonate age key). `dispatch.yaml.example` is the committed template.

`dispatch.yaml` was previously tracked in Git history and must not be committed again. If the repository was pushed with that history, rotate the exposed Featherless key and purge the historical file before sharing the repository.

Rotate / refresh the key:

```sh
SOPS_AGE_KEY_FILE=/home/aleks/data/keys/impersonate-age.txt \
  sops -d --extract '["FEATHERLESS_API_KEY"]' \
  /home/aleks/data/projects/personal/repos/renako/secrets/hermes.env > /tmp/opencode/fkey
# then paste the value into dispatch.yaml (PI_API_KEY) and rm /tmp/opencode/fkey
```

Worker runs in the Kali worker container (`cairn-worker-container`, digest-pinned) which also has `codex` and `claude-code` CLIs installed — swap the worker `type` if a different CLI provider is wanted.

## Updating

1. Check upstream: `gh release view -R oritera/Cairn`
2. Change the `#v<tag>` in both `build.context` entries in `docker-compose.yml`
3. `docker compose build --pull && docker compose up -d`