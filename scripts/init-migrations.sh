#!/bin/bash
set -euo pipefail
for f in /docker-entrypoint-initdb.d/migrations/*.sql; do
  echo "Applying $f"
  psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f "$f"
done
