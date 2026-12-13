#!/usr/bin/env bash
set -euo pipefail
source "$HATCH_HOOK_RUNTIME"

# Poll Binance copy-trading position history (closed segments + realized PnL)
# via the Python watcher; it prints one JSON decision line.
OUT="$(python3 "$HOME/hooks/scripts/aoying_segments.py" 2>/tmp/aoying-segments-err.txt)" || {
  log "script_error" "$(jq -nc --arg e "$(head -c 200 /tmp/aoying-segments-err.txt)" '{error:$e}')"
  silent "script_error" '{"source":"binance-position-history"}'
  exit 0
}

DECISION="$(printf '%s' "$OUT" | jq -r '.decision // "silent"')"
REASON="$(printf '%s' "$OUT" | jq -r '.reason // "no_change"')"
PAYLOAD="$(printf '%s' "$OUT" | jq -c '.payload // {}')"

log "observation" "$(jq -nc --arg r "$REASON" --argjson p "$PAYLOAD" '{reason:$r, payload:$p}')"

if [ "$DECISION" = "wake" ]; then
  wake "$REASON" "$PAYLOAD"
else
  silent "$REASON" "$PAYLOAD"
fi
