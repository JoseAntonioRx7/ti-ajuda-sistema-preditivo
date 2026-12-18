#!/bin/sh
# Backup do banco a cada BACKUP_INTERVAL_SECONDS (padrão: 1 dia), em formato custom do
# pg_dump, guardando os últimos BACKUP_KEEP_DAYS dias. Restaurar: docs/IMPLANTACAO.md.
set -eu
KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"
INTERVAL="${BACKUP_INTERVAL_SECONDS:-86400}"

while true; do
  file="/backups/tiajuda-$(date -u +%Y%m%dT%H%M%SZ).dump"
  if pg_dump --host db --username tiajuda --dbname tiajuda --format custom --file "$file.part"; then
    mv "$file.part" "$file"
    echo "backup ok: $file ($(du -h "$file" | cut -f1))"
  else
    rm -f "$file.part"
    echo "BACKUP FALHOU em $(date -u +%FT%TZ)" >&2
  fi
  find /backups -name 'tiajuda-*.dump' -mtime +"$KEEP_DAYS" -delete
  sleep "$INTERVAL"
done
