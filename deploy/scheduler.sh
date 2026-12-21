#!/bin/sh
# Jednoduchý plánovač: volá interné úlohy API v internej sieti kontajnerov (bez Vercelu a bez systémového cronu).
set -u
API="${API_URL:-http://api:8000}"
last_notify=0
last_index=0
echo "Plánovač beží: upozornenia každých ${NOTIFY_EVERY}s, čítanie dokumentov každých ${INDEX_EVERY}s."
while true; do
  now=$(date +%s)
  if [ $((now - last_index)) -ge "$INDEX_EVERY" ]; then
    curl -fsS -m 120 -X POST -H "Authorization: Bearer ${CRON_SECRET}" "$API/api/v1/internal/documents/text-index/run" \
      || echo "Čítanie dokumentov zlyhalo (skúsi sa znova)."
    echo; last_index=$now
  fi
  if [ $((now - last_notify)) -ge "$NOTIFY_EVERY" ]; then
    curl -fsS -m 120 -X POST -H "Authorization: Bearer ${CRON_SECRET}" "$API/api/v1/internal/notifications/run" \
      || echo "Odoslanie upozornení zlyhalo (napr. nie je nastavené SMTP)."
    echo; last_notify=$now
  fi
  sleep 30
done
