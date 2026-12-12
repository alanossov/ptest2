#!/usr/bin/env bash
# Ensure a MikroTik web-admin login exists on 10.5.0.1.
#
#   1. enable the www (webfig) service on port 80
#   2. ensure user 'aleks' exists, group=full (group policy includes 'web'),
#      password aleks.1234
#
# Runs inside the Cairn worker container (paramiko only there).
#
# Usage:
#   WORKER=cairn-dispatch-proj_004 ./result2/web_admin.sh
#
# RouterOS commands executed on the router:
#   /ip service enable www
#   /user add name="aleks" group=full password="aleks.1234"   (or /user set ...)
#
# Login: http://10.5.0.1/  user 'aleks'  password 'aleks.1234'

set -euo pipefail

WORKER="${WORKER:-cairn-dispatch-proj_004}"
HERE="$(cd "$(dirname "$0")" && pwd)"
ROUTER="${ROUTER:-10.5.0.1}"
RUSER="${RUSER:-aleks}"
RPASS="${RPASS:-aleks.1234}"
RGROUP="${RGROUP:-full}"

docker inspect -f '{{.State.Running}}' "$WORKER" 2>/dev/null | grep -qx true || {
  echo "worker container not running: $WORKER" >&2; exit 1; }

docker cp "$HERE/mikrotik_web_admin.py" "$WORKER:/home/kali/workspace/mikrotik_web_admin.py"

docker exec "$WORKER" python3 /home/kali/workspace/mikrotik_web_admin.py \
  "$RUSER" "$RPASS" "$RGROUP"

echo
echo "== web login check =="
code=$(curl -sS -m 8 -o /dev/null -w '%{http_code}' "http://$ROUTER/" || true)
echo "GET http://$ROUTER/ -> $code"
echo "login: http://$ROUTER/  user=$RUSER  password=$RPASS"
