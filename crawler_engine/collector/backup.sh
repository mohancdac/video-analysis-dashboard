#!/usr/bin/env bash
# pg_dump backup of the collector database; keeps the newest $BACKUP_KEEP dumps.
# Daily at 02:00 via cron (crontab -e):
#   0 2 * * * /full/path/to/crawler_engine/collector/backup.sh >> $HOME/similarity-data/backups/backup.log 2>&1
# Restore: docker exec -i similarity_db pg_restore -U similarity -d similarity --clean < <dump file>
set -euo pipefail

DATA_DIR="${SIMILARITY_DATA_DIR:-$HOME/similarity-data}"
KEEP="${BACKUP_KEEP:-14}"
mkdir -p "$DATA_DIR/backups"

out="$DATA_DIR/backups/similarity_$(date +%Y%m%d_%H%M%S).dump"
docker exec similarity_db pg_dump -U similarity -Fc similarity > "$out"
ls -1t "$DATA_DIR"/backups/*.dump | tail -n +$((KEEP + 1)) | xargs -r rm --
echo "Backup written: $out"
