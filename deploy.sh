#!/usr/bin/env bash
# Überträgt den Quellcode auf den Pi, baut dort das Image und startet den Container.
# Nutzung: ./deploy.sh [user@host]
set -euo pipefail

HOST="${1:-fred@192.168.178.146}"
DIR="running_app"

cd "$(dirname "$0")"

tar czf - \
  --exclude=node_modules --exclude=.venv --exclude=__pycache__ --exclude=.pytest_cache \
  --exclude=frontend/dist --exclude=data --exclude=.env --exclude=.git \
  . | ssh "$HOST" "mkdir -p ~/$DIR && tar xzf - -C ~/$DIR"

ssh "$HOST" "cd ~/$DIR && docker compose up -d --build && docker image prune -f >/dev/null"
ssh "$HOST" "for i in \$(seq 20); do curl -fs http://127.0.0.1:8080/api/health && exit 0; sleep 1; done; exit 1" \
  && echo " -> läuft" || { echo "Healthcheck fehlgeschlagen"; exit 1; }
