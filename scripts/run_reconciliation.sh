#!/usr/bin/env bash
# Triggers a reconciliation run via the API, logs the result, and exits
# non-zero if the mismatch count exceeds MISMATCH_ALERT_THRESHOLD.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
LOG_FILE="$PROJECT_ROOT/logs/manual_runs.log"

API_HOST="${API_HOST:-http://localhost:8000}"
MISMATCH_ALERT_THRESHOLD="${MISMATCH_ALERT_THRESHOLD:-50}"

mkdir -p "$(dirname "$LOG_FILE")"

TIMESTAMP="$(date -u +"%Y-%m-%dT%H:%M:%SZ")"

RESPONSE="$(curl -sS -w '\n%{http_code}' "$API_HOST/reconciliation/run")"
HTTP_CODE="$(echo "$RESPONSE" | tail -n1)"
BODY="$(echo "$RESPONSE" | sed '$d')"

echo "{\"timestamp\": \"$TIMESTAMP\", \"http_code\": $HTTP_CODE, \"response\": $BODY}" >> "$LOG_FILE"

if [ "$HTTP_CODE" -ge 400 ]; then
    echo "[$TIMESTAMP] Reconciliation run failed with HTTP $HTTP_CODE" >&2
    echo "$BODY" >&2
    exit 1
fi

MISMATCH_COUNT="$(python3 -c "import json,sys; print(json.loads(sys.argv[1])['summary']['mismatch_count'])" "$BODY" 2>/dev/null || echo -1)"

echo "[$TIMESTAMP] Reconciliation run complete. mismatch_count=$MISMATCH_COUNT threshold=$MISMATCH_ALERT_THRESHOLD"

if [ "$MISMATCH_COUNT" -lt 0 ]; then
    echo "[$TIMESTAMP] Could not parse mismatch_count from response" >&2
    exit 1
fi

if [ "$MISMATCH_COUNT" -gt "$MISMATCH_ALERT_THRESHOLD" ]; then
    echo "[$TIMESTAMP] ALERT: mismatch_count ($MISMATCH_COUNT) exceeds threshold ($MISMATCH_ALERT_THRESHOLD)" >&2
    exit 1
fi

exit 0
