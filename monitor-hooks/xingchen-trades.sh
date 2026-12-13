#!/usr/bin/env bash
set -euo pipefail
source "$HATCH_HOOK_RUNTIME"

PID="4751838302089254401"
URL="https://www.binance.com/bapi/futures/v1/friendly/future/copy-trade/lead-portfolio/order-history"
STATE="$HOME/hooks/state/xingchen-trades.json"
UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
NOW_BJ="$(TZ=Asia/Shanghai date '+%Y-%m-%d %H:%M:%S')"
NOW_MS="$(date +%s%3N)"
START_MS="$(( NOW_MS - 48 * 3600 * 1000 ))"

fetch_page() {
  local page="$1"
  local body
  body="$(jq -nc --arg pid "$PID" --argjson s "$START_MS" --argjson e "$NOW_MS" --argjson p "$page" \
    '{portfolioId:$pid, startTime:$s, endTime:$e, pageNumber:$p, pageSize:100}')"
  curl --fail --silent --show-error --max-time 10 -X POST \
    -H "User-Agent: $UA" \
    -H "Accept: application/json" \
    -H "Content-Type: application/json" \
    -H "clienttype: web" \
    -H "Origin: https://www.binance.com" \
    -H "Referer: https://www.binance.com/zh-CN/copy-trading/lead-details/${PID}" \
    --data "$body" \
    "$URL" 2>/tmp/xingchen-trades-curl-err.txt
}

# Fetch the public "latest trade records" (order history) feed; up to 3 pages.
# Sets globals RESP, CODE, TOTAL, LISTS. Returns non-zero only on curl failure.
fetch_all() {
  RESP="$(fetch_page 1)" || return 1
  CODE="$(printf '%s' "$RESP" | jq -r '.code // "null"')"
  TOTAL="$(printf '%s' "$RESP" | jq -r '.data.total // 0')"
  LISTS="$(printf '%s' "$RESP" | jq -c '.data.list // []')"
  if [ "$CODE" = "000000" ] && [ "$TOTAL" -gt 100 ]; then
    local p R
    for p in 2 3; do
      R="$(fetch_page "$p")" || break
      [ "$(printf '%s' "$R" | jq -r '.code // "null"')" = "000000" ] || break
      LISTS="$(jq -nc --argjson a "$LISTS" --argjson b "$(printf '%s' "$R" | jq -c '.data.list // []')" '$a + $b')"
      [ "$TOTAL" -le $(( p * 100 )) ] && break
    done
  fi
  return 0
}

if ! fetch_all; then
  log "fetch_failed" "$(jq -nc --arg e "$(head -c 200 /tmp/xingchen-trades-curl-err.txt)" '{error:$e}')"
  silent "fetch_failed" '{"source":"binance-order-history"}'
  exit 0
fi

# This endpoint rate-limits bursts (code 11012005): back off once and retry.
if [ "$CODE" = "11012005" ]; then
  sleep 5
  fetch_all || true
fi

if [ "$CODE" != "000000" ]; then
  log "bad_code" "$(jq -nc --arg c "$CODE" '{code:$c}')"
  silent "bad_code" "$(jq -nc --arg c "$CODE" '{code:$c}')"
  exit 0
fi

# Normalize: action derived from positionSide+side; identity = time|symbol|action|avgPrice|qty.
CUR="$(printf '%s' "$LISTS" | jq -c '
  def act: if .positionSide == "LONG" then (if .side == "BUY" then "开多" else "平多" end)
           elif .positionSide == "SHORT" then (if .side == "SELL" then "开空" else "平空" end)
           else "其他" end;
  [ .[]
    | { key: ((.orderTime | tostring) + "|" + .symbol + "|" + act + "|" + (.avgPrice | tostring) + "|" + (.executedQty | tostring)),
        time_bj: ((.orderTime / 1000 + 28800) | strftime("%Y-%m-%d %H:%M:%S")),
        order_time: .orderTime,
        symbol: .symbol,
        action: act,
        position_side: (.positionSide // ""),
        side: (.side // ""),
        qty: ((.executedQty // "0") | tostring),
        avg_price: ((.avgPrice // "0") | tostring),
        notional: ((((.executedQty | tonumber? // 0) * (.avgPrice | tonumber? // 0)) * 100 | round) / 100),
        fill_pnl: ((.totalPnl // "0") | tostring) }
    | select(.symbol != "")
  ] | sort_by(.order_time)')"
COUNT="$(printf '%s' "$CUR" | jq 'length')"
log "observation" "$(jq -nc --argjson n "$COUNT" --arg t "$NOW_BJ" '{entries:$n, at_bj:$t}')"

# First run ever: establish baseline from the current window, stay silent.
if [ ! -f "$STATE" ]; then
  if [ "${HATCH_HOOK_DRY_RUN:-0}" != "1" ]; then
    printf '%s\n' "$(jq -nc --argjson e "$CUR" '{entries:$e}')" > "$STATE"
  fi
  silent "baseline_initialized" "$(jq -nc --argjson n "$COUNT" '{entries:$n}')"
  exit 0
fi

PREV="$(cat "$STATE")"

# New = current entries whose identity was not in the stored set.
NEW="$(jq -nc --argjson prev "$PREV" --argjson cur "$CUR" '
  ($prev.entries // [] | map(.key)) as $keys
  | [ $cur[] | select(.key as $k | $keys | index($k) | not) ]')"

# Merge (union, keep newest 300) and persist unless dry run.
MERGED="$(jq -nc --argjson prev "$PREV" --argjson cur "$CUR" '
  {entries: ((($prev.entries // []) + $cur) | unique_by(.key) | sort_by(.order_time) | .[-300:])}')"
if [ "${HATCH_HOOK_DRY_RUN:-0}" != "1" ]; then
  printf '%s\n' "$MERGED" > "$STATE"
fi

NEWCOUNT="$(printf '%s' "$NEW" | jq 'length')"
if [ "$NEWCOUNT" = "0" ]; then
  silent "no_change" "$(jq -nc --argjson n "$COUNT" '{entries:$n}')"
  exit 0
fi

PAYLOAD="$(jq -nc --argjson e "$NEW" --arg t "$NOW_BJ" --arg src "https://www.binance.com/zh-CN/copy-trading/lead-details?portfolioId=4751838302089254401" '
  {at_bj: $t, source: $src, new_entries: $e}')"
wake "new_trades" "$PAYLOAD"
