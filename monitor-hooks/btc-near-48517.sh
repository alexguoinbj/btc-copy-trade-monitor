#!/usr/bin/env bash
set -euo pipefail
source "$HATCH_HOOK_RUNTIME"

# One-shot alert: BTCUSDT rising back to near Aoying's 2026-12-07 afternoon
# short average (48,517). Trigger line: price >= 48,300 (within ~0.45%).
# Fires once, then disables itself.
TRIGGER=48300
SHORT_AVG=48517
URL="https://www.binance.com/api/v3/ticker/price?symbol=BTCUSDT"
STATE="$HOME/hooks/state/btc-near-48517.json"
UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
NOW_BJ="$(TZ=Asia/Shanghai date '+%Y-%m-%d %H:%M:%S')"

if ! RESP="$(curl --fail --silent --show-error --max-time 10 \
    -H "User-Agent: $UA" \
    -H "Accept: application/json" \
    "$URL" 2>/tmp/btc-near-48517-curl-err.txt)"; then
  log "fetch_failed" "$(jq -nc --arg e "$(head -c 200 /tmp/btc-near-48517-curl-err.txt)" '{error:$e}')"
  silent "fetch_failed" '{"source":"binance-spot-ticker"}'
  exit 0
fi

PRICE="$(printf '%s' "$RESP" | jq -r '.price // empty')"
if [ -z "$PRICE" ]; then
  log "bad_response" "$(jq -nc --arg r "$(printf '%s' "$RESP" | head -c 200)" '{resp:$r}')"
  silent "bad_response" '{"source":"binance-spot-ticker"}'
  exit 0
fi

log "observation" "$(jq -nc --argjson p "$PRICE" --arg t "$NOW_BJ" '{price:$p, at_bj:$t}')"

# Already fired once: stay silent and make sure polling stops.
if [ -f "$STATE" ] && [ "$(jq -r '.triggered // false' "$STATE")" = "true" ]; then
  disable_after_run
  silent "already_triggered" "$(jq -nc --argjson p "$PRICE" '{price:$p}')"
  exit 0
fi

ABOVE="$(jq -n --argjson p "$PRICE" --argjson t "$TRIGGER" 'if $p >= $t then 1 else 0 end')"

if [ "$ABOVE" = "1" ]; then
  if [ "${HATCH_HOOK_DRY_RUN:-0}" != "1" ]; then
    printf '%s\n' "$(jq -nc --argjson p "$PRICE" --arg t "$NOW_BJ" \
      '{triggered:true, price:$p, at_bj:$t}')" > "$STATE"
  fi
  disable_after_run
  PAYLOAD="$(jq -nc --argjson p "$PRICE" --argjson avg "$SHORT_AVG" --argjson trig "$TRIGGER" --arg t "$NOW_BJ" '
    { at_bj: $t,
      price: (($p * 100 | round) / 100),
      short_avg: $avg,
      trigger: $trig,
      diff_usd: (((($p - $avg) * 100) | round) / 100),
      diff_pct: (((($p - $avg) / $avg * 100) * 1000 | round) / 1000) }')"
  wake "btc_near_short_avg" "$PAYLOAD"
  exit 0
fi

# Below trigger: init/update state, stay silent.
if [ "${HATCH_HOOK_DRY_RUN:-0}" != "1" ]; then
  printf '%s\n' "$(jq -nc --argjson p "$PRICE" --arg t "$NOW_BJ" \
    '{triggered:false, last_price:$p, at_bj:$t}')" > "$STATE"
fi
silent "below_trigger" "$(jq -nc --argjson p "$PRICE" --argjson trig "$TRIGGER" '{price:$p, trigger:$trig}')"
