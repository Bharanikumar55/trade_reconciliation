#!/usr/bin/env bash
# Deletes report files older than REPORT_RETENTION_DAYS. Safe to run as a daily cron job.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
REPORTS_DIR="$PROJECT_ROOT/reports"
LOG_FILE="$PROJECT_ROOT/logs/cleanup.log"

REPORT_RETENTION_DAYS="${REPORT_RETENTION_DAYS:-30}"

mkdir -p "$REPORTS_DIR" "$(dirname "$LOG_FILE")"

TIMESTAMP="$(date -u +"%Y-%m-%dT%H:%M:%SZ")"
DELETED_COUNT=0

while IFS= read -r -d '' file; do
    echo "[$TIMESTAMP] Deleting old report: $file" >> "$LOG_FILE"
    rm -f -- "$file"
    DELETED_COUNT=$((DELETED_COUNT + 1))
done < <(find "$REPORTS_DIR" -maxdepth 1 -type f -name "reconciliation_report_*" -mtime "+$REPORT_RETENTION_DAYS" -print0)

echo "[$TIMESTAMP] Cleanup complete. Deleted $DELETED_COUNT report file(s) older than $REPORT_RETENTION_DAYS days." >> "$LOG_FILE"
echo "[$TIMESTAMP] Cleanup complete. Deleted $DELETED_COUNT report file(s) older than $REPORT_RETENTION_DAYS days."
