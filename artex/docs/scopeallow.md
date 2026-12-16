Set it correctly from the start
In Task → Overview → Test scope:
1. Keep the task paused initially.
2. Select Subdomain.
3. Add each exact hostname:
- dev.tolaxis.dev
- dev.ttp.tolaxis.dev
4. Confirm each row shows source Manual.
5. Resume the task.
Despite the “coverage scope, not enforced” label, the Add button uses the operator endpoint:
POST /api/tasks/{id}/scope
It sets approved_by_operator=true. If an Agent row already exists, adding the same kind and hostname promotes that row to Manual rather than creating a duplicate.
Use Subdomain, not root domain tolaxis.dev, unless you intentionally want to authorize every subdomain.
API equivalent
Get artex_token from the browser’s local storage, then:
TASK_ID=1
ARTEX_TOKEN='...'

curl -sS -X POST "http://127.0.0.1:8787/api/tasks/$TASK_ID/scope" \
  -H "Authorization: Bearer $ARTEX_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"kind":"subdomain","value":"dev.tolaxis.dev","reason":"operator approved"}'

curl -sS -X POST "http://127.0.0.1:8787/api/tasks/$TASK_ID/scope" \
  -H "Authorization: Bearer $ARTEX_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"kind":"subdomain","value":"dev.ttp.tolaxis.dev","reason":"operator approved"}'
Check the approval in PostgreSQL
docker compose exec -T postgres psql -U artex -d artex -P pager=off -c "
SELECT id, domain, source, expanded, approved_by_operator
FROM task_scope
WHERE task_id=1
ORDER BY id;"
Expected:
source=manual
approved_by_operator=t
Check the effective egress-proxy configuration
The proxy container is artex-egress-<task_id>:
TASK_ID=1

docker inspect "artex-egress-$TASK_ID" \
  --format '{{range .Config.Env}}{{println .}}{{end}}' |
  grep '^ARTEX_SCOPE_'
Expected:
ARTEX_SCOPE_DOMAINS=dev.tolaxis.dev,dev.ttp.tolaxis.dev
ARTEX_SCOPE_CIDRS=
This is the authoritative check for what the worker can reach. The proxy reads its scope when the worker starts. If approval changes while the proxy already exists, ARTEX recreates it on the next worker execution.
Other useful diagnostics
# Effective proxy logs
docker logs artex-egress-1

# Runner activity, including proxy recreation
docker compose logs -f artex-runner

# Per-connection allow/deny decisions
tail -f data/egress-audit/1/egress.jsonl
The target-gate approval is separate: it clears the tool-call approval gate but does not grant worker egress. Only operator-approved Manual scope or an enabled task allow rule grants egress.