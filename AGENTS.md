# AGENTS.md

- This repo holds Docker Compose configuration and usage documentation. Cairn's source lives upstream at `oritera/Cairn` (AI state-space search / autonomous pentesting engine; not the old jasondostal/cairn-mcp).
- Compose is based on upstream `docker-compose.yaml` at tag `v0.2.1`, with these changes: pinned build context (`https://github.com/oritera/Cairn.git#v0.2.1`; the `.git` suffix is required by BuildKit), data dir under `./data/cairn/`, and the worker image pinned by digest in `dispatch.yaml`.
- There is no published server image — both services build from source (`docker compose build`). Validate with `docker compose config -q`.
- `dispatch.yaml` is the dispatcher config (workers, model backends, limits) and is mounted into `cairn-dispatcher`. It holds the Featherless API key, so it is gitignored and must stay untracked; committed template is `dispatch.yaml.example`. The dispatcher does NOT interpolate `${VAR}` — keys must be literal in the file. `dispatch.yaml` was purged from local history on 2026-12-05 (filter-branch); the exposed key must still be rotated.
- LLM: Featherless.ai (`https://api.featherless.ai/v1`) via the `pi` worker driver, key decrypted from `renako/secrets/hermes.env` (see README). Model confirmed live against `/v1/models` and `/v1/chat/completions` on 2026-12-05: `deepseek-ai/DeepSeek-V4.1-Flash` (worker default; 262144 context). The previously configured `deepseek-ai/DeepSeek-V4-Pro` was no longer listed by the API.
- Worker image tags: GHCR `oritera/cairn-worker-container` publishes only `:latest` and `:buildcache`; pin by digest.
- Get versions from GitHub (`gh release view -R oritera/Cairn`), never from memory.
- Operational guide: `docs/usage.md`. It covers startup, persistence, API/web project workflows, worker inspection, and scoped website-assessment commands.
