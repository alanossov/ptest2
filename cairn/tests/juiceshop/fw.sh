#!/usr/bin/env bash
# Restrict the Juice Shop published port to ALLOW_IP, using the DOCKER-USER
# chain (the only iptables chain Docker does not override). ufw cannot do
# this for published container ports.
#
# Usage:
#   sudo ./fw.sh up      # apply allow-only-ALLOW_IP rule
#   sudo ./fw.sh down    # remove the rules
#   sudo ./fw.sh status  # show current DOCKER-USER rules
set -euo pipefail

cd "$(dirname "$0")"
# shellcheck disable=SC1091
set -a; . ./.env; set +a

PORT="${HOST_PORT:-3000}"
IP="${ALLOW_IP:?set ALLOW_IP in .env}"

rules_down() {
  # delete our rules if present (ignore if absent)
  while iptables -C DOCKER-USER -p tcp --dport "$PORT" -s "$IP" -j RETURN 2>/dev/null; do
    iptables -D DOCKER-USER -p tcp --dport "$PORT" -s "$IP" -j RETURN
  done
  while iptables -C DOCKER-USER -p tcp --dport "$PORT" -j DROP 2>/dev/null; do
    iptables -D DOCKER-USER -p tcp --dport "$PORT" -j DROP
  done
}

case "${1:-}" in
  up)
    rules_down                 # idempotent: clear first
    # allow ALLOW_IP, then drop everyone else for this port
    iptables -I DOCKER-USER 1 -p tcp --dport "$PORT" -j DROP
    iptables -I DOCKER-USER 1 -p tcp --dport "$PORT" -s "$IP" -j RETURN
    echo "Port $PORT now reachable only from $IP"
    ;;
  down)
    rules_down
    echo "Rules removed; port $PORT open per Docker defaults"
    ;;
  status)
    iptables -L DOCKER-USER -n -v --line-numbers
    ;;
  *)
    echo "usage: sudo $0 {up|down|status}" >&2; exit 1 ;;
esac
