# Cairn usage guide

This repository runs Cairn v0.2.1 as two Compose services:

- `cairn-server`: HTTP API and web interface on `http://127.0.0.1:8000`.
- `cairn-dispatcher`: schedules work and runs one Kali worker container per active project.

The real API key is already present in the gitignored `dispatch.yaml`. Do not commit or print that file.

## 1. Start and verify

```sh
cd /home/aleks/data/projects/personal/repos/ptest2
docker pull ghcr.io/oritera/cairn-worker-container@sha256:d90d40b7c634b8d5dc9464e04b863a185b9efe964ffd2b246f6e5cbc2a2ef053
docker compose build --pull
docker compose up -d
docker compose ps
curl -fsS http://127.0.0.1:8000/projects
```

The worker image is large; pull it before the first startup so the dispatcher does not wait on it during its health check.

Expected: the server becomes `healthy`; the dispatcher becomes `running`. The first dispatcher start performs an LLM health check. To repeat it without scheduling projects:

```sh
docker compose run --rm --no-deps cairn-dispatcher \
  uv run cairn dispatch --config dispatch.yaml --startup-healthcheck-only
```

Useful logs:

```sh
docker compose logs -f cairn-server
docker compose logs -f cairn-dispatcher
```

The web UI's **Log** tab is a timeline reconstructed from the project graph, not raw worker output. Use dispatcher logs for task failures and worker previews.

Stop without deleting data:

```sh
docker compose down
```

## 2. Persistence and backup

Cairn's project graph is stored in SQLite at `data/cairn/cairn.db`. The Compose bind mount preserves it across container replacement and `docker compose down`.

The worker container's workspace is also retained after a project completes because `dispatch.yaml` sets `container.completed_action: stop`. The stopped container is named `cairn-dispatch-<project_id>`. Cairn v0.2.1 can leave a stale worker container after a project is deleted, so copy important workspace files before deleting a project and remove the stale container manually if needed.

When copying a workspace out with `docker cp`, note the snapshot contains `AGENTS.md` and `CLAUDE.md` (Kali CTF instructions for the worker, with an unfilled external-IP placeholder) plus a `.git` skeleton. Agent harnesses auto-load any `AGENTS.md`/`CLAUDE.md` found in their session tree as instructions, so after extracting, rename or remove those files (or extract outside agent-visible directories) — their directives apply to the worker container, not the host.

Back up consistently:

```sh
docker compose stop
tar -czf "cairn-backup-$(date +%Y%m%d-%H%M%S).tar.gz" data/cairn/
docker compose up -d
```

Do not copy only `cairn.db` while the server is running; SQLite may also have WAL data in `cairn.db-wal` and `cairn.db-shm`.

## 3. Create an automated web assessment

Cairn has no project-management CLI in v0.2.1. Create projects through the HTTP API or web interface. The API is best for automation.

### Recommended project prompt

Use a narrow origin, a measurable goal, and hints that constrain tools and impact:

- **Origin**: exact authorized URL, allowed hosts, paths, and exclusions.
- **Goal**: what must be proven for completion.
- **Hints**: reconnaissance order, rate limits, forbidden actions, and evidence requirements.

Example:

```sh
response=$(curl -fsS -X POST http://127.0.0.1:8000/projects \
  -H 'Content-Type: application/json' \
  --data-binary @- <<'JSON'
{
  "title": "Authorized assessment - example.test",
  "origin": "Authorized target: https://app.example.test. Allowed hosts: app.example.test only. Allowed paths: / and paths discovered on that host. Exclude third-party and CDN hosts.",
  "goal": "Assess the web application for exploitable vulnerabilities. Complete only after confirmed findings include reproducible request evidence, affected endpoint or component, impact, and remediation; or after a concise negative assessment records the surfaces and checks attempted.",
  "hints": [
    {
      "creator": "operator",
      "content": "This is an explicitly authorized assessment. Stay within the origin scope. Do not target third-party, CDN, identity-provider, or unrelated hosts discovered in responses."
    },
    {
      "creator": "operator",
      "content": "Start with low-impact discovery: curl/httpx for headers and technology, nikto for configuration checks, katana for same-host URL discovery, then dirsearch or ffuf with a conservative rate limit. Save raw output under /home/kali/workspace and cite file paths in facts."
    },
    {
      "creator": "operator",
      "content": "Validate only high-confidence findings with minimal requests. Do not brute-force credentials, deny service, modify or delete data, install persistence, or exfiltrate data. Stop when the goal is met or the scoped surface is exhausted."
    }
  ]
}
JSON
)
project_id=$(jq -r '.project.id' <<<"$response")
printf 'Created %s\n' "$project_id"
```

If `jq` is unavailable, use:

```sh
python3 -c 'import json,sys; print(json.load(sys.stdin)["project"]["id"])' <<<"$response"
```

### Inspect progress

```sh
curl -fsS "http://127.0.0.1:8000/projects/$project_id" | jq
curl -fsS "http://127.0.0.1:8000/projects/$project_id/export?format=yaml"
curl -fsS "http://127.0.0.1:8000/projects/$project_id/export?format=timeline"
```

The web interface provides the same data as an interactive fact/intent graph:

```sh
# Open in a browser on the host:
# http://127.0.0.1:8000
```

In the web interface:

1. Select **New Project**.
2. Enter the same origin, goal, and hints.
3. Watch the graph and **Log** tab for facts, intents, workers, and heartbeats.
4. Use **Hint** to steer a running assessment.
5. Use **Stop** / **Resume** to pause or continue a project.
6. Use **Snapshot** for the YAML graph or **Replay** for a timeline replay.

FastAPI also exposes interactive API documentation at `http://127.0.0.1:8000/docs` and its schema at `http://127.0.0.1:8000/openapi.json`.

### Add guidance while running

```sh
curl -fsS -X POST "http://127.0.0.1:8000/projects/$project_id/hints" \
  -H 'Content-Type: application/json' \
  -d '{"creator":"operator","content":"Prioritize /api endpoints; do not test logout or account-lockout behavior."}'
```

### Pause, resume, or delete

```sh
# Pause
curl -fsS -X PUT "http://127.0.0.1:8000/projects/$project_id/status" \
  -H 'Content-Type: application/json' \
  -d '{"status":"stopped"}'

# Resume
curl -fsS -X PUT "http://127.0.0.1:8000/projects/$project_id/status" \
  -H 'Content-Type: application/json' \
  -d '{"status":"active"}'

# Delete the project
curl -fsS -X DELETE "http://127.0.0.1:8000/projects/$project_id"

# Cairn v0.2.1 may leave the stopped worker container; remove it if no longer needed
docker rm -f "cairn-dispatch-$project_id"
```

A completed project can be reopened if its completion was incorrect:

```sh
curl -fsS -X POST "http://127.0.0.1:8000/projects/$project_id/reopen" \
  -H 'Content-Type: application/json' \
  -d '{"creator":"operator","description":"The reported result did not satisfy the goal; continue the scoped assessment."}'
```

## 4. Inspect the worker container

List project workers:

```sh
docker ps -a --filter 'name=cairn-dispatch-'
```

Open a shell in a worker:

```sh
docker exec -it cairn-dispatch-proj_001 bash
```

Useful paths inside the worker:

```sh
cd /home/kali/workspace
ls -la
find . -maxdepth 2 -type f -printf '%p %s bytes\n'
```

The worker image includes Kali tooling such as `curl`, `nikto`, `naabu`, `nmap`, `dirsearch`, `ffuf`, `katana`, `nuclei`, `dalfox`, `netexec`, PoC collections, and Playwright. Check the exact image contents when needed:

```sh
docker run --rm --entrypoint sh \
  ghcr.io/oritera/cairn-worker-container@sha256:d90d40b7c634b8d5dc9464e04b863a185b9efe964ffd2b246f6e5cbc2a2ef053 \
  -lc 'command -v curl httpx nikto naabu nmap dirsearch ffuf katana nuclei dalfox netexec playwright-cli'
```

For a low-impact manual web check inside the worker:

```sh
curl -sS -D /tmp/headers.txt -o /tmp/body.html https://app.example.test/
httpx -u https://app.example.test -status-code -title -tech-detect
nikto -host https://app.example.test -maxtime 5m
katana -u https://app.example.test -d 3 -jc
nuclei -u https://app.example.test -severity info,low -rate-limit 10 -concurrency 2
```

Use these as examples, not an authorization policy. For automated runs, put the approved tool sequence and rate limits in project hints. Keep output in `/home/kali/workspace` and reference raw files from Cairn facts.

## 5. Switch the LLM model

`dispatch.yaml` carries one active worker plus commented alternatives. To switch:

1. Comment the active worker line under `workers:`.
2. Uncomment one alternative line.
3. Restart the dispatcher:

```sh
docker compose restart cairn-dispatcher
```

Verify the new model before scheduling work:

```sh
docker compose run --rm --no-deps cairn-dispatcher \
  uv run cairn dispatch --config dispatch.yaml --startup-healthcheck-only
```

Catalog (Featherless, checked 2026-12-09; in/out = USD per 1M tokens):

| Model | Vision | In | Out | Context |
|---|---|---|---|---|
| `zai-org/GLM-5.3-Flash` | yes | 0.15 | 0.5 | 262144 |
| `Qwen/Qwen3.8-Flash-Next` | yes | 0.15 | 0.5 | 262144 |
| `MiniMaxAI/MiniMax-M3.1-Flash` | yes | 0.15 | 0.6 | 1048576 |
| `deepseek-ai/DeepSeek-V4.1-Flash-1017` | no | 0.225 | 0.9 | 262144 |
| `Qwen/Qwen3.8-27B` | yes | 0.4 | 3 | 262144 |
| `Qwen/Qwen3.8-2.4T-A95B` | no | 1 | 4 | 262144 |
| `zai-org/GLM-5.3` | no | 1.4 | 4.4 | 262144 |
| `moonshotai/Kimi-K3` | yes | 3 | 15 | 262144 |
| `deepseek-ai/DeepSeek-V4.1-Flash` | no | 0.3 | 1.2 | 262144 |

Notes:

- `Qwen/Qwen3.8-2.4T-A95B` is not listed in `/v1/models` but serves `/v1/chat/completions`; it was verified live.
- Featherless does not flag `tool_use` for `deepseek-ai/DeepSeek-V4.1-Flash-1017`, but it does emit `tool_calls` — verified live.
- Upstream v0.2.1's pi driver sends no `max_tokens`; pi defaults to 16384 output tokens regardless of the model's own limit.
- `Qwen/Qwen3.8-27B` costs 2 Featherless concurrency units instead of 4, so its worker uses `max_running: 4`.

## 6. Cairn CLI inside the app containers

The v0.2.1 CLI only manages the server and dispatcher; it does not create projects.

```sh
docker compose exec cairn-server uv run cairn --help
docker compose exec cairn-server uv run cairn serve --help
docker compose exec cairn-dispatcher uv run cairn dispatch --help
```

Run one dispatcher scheduling iteration for diagnostics only while the normal dispatcher is stopped:

```sh
docker compose stop cairn-dispatcher
docker compose run --rm --no-deps cairn-dispatcher \
  uv run cairn dispatch --config dispatch.yaml --once
docker compose start cairn-dispatcher
```

Do not run a second dispatcher alongside the normal one: upstream v0.2.1 assumes one dispatcher instance.

## 7. Operational cautions

- Use Cairn only on systems you own or have explicit written permission to test.
- Keep the API bound to localhost. It has no authentication; do not expose port 8000 to an untrusted network.
- The dispatcher mounts `/var/run/docker.sock`. Anyone who can modify `dispatch.yaml` or control the dispatcher can effectively control the Docker host.
- Worker containers use host networking. Their network reachability is the host's network reachability.
- Keep project origins narrow. Explicitly exclude third parties, shared infrastructure, authentication providers, and unrelated internal hosts. Cairn does not enforce scope; enforce it with firewall/network policy.
- The default prompts are intentionally persistent. Set a bounded goal and hints that forbid denial of service, destructive changes, persistence, and bulk data access.
- `dispatch.yaml` contains a literal API key because Cairn does not interpolate environment variables. Keep it mode `0600` and gitignored.
