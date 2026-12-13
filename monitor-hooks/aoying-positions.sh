#!/usr/bin/env bash
set -euo pipefail
source "$HATCH_HOOK_RUNTIME"

PID="5075281354358777856"
URL="https://www.binance.com/bapi/futures/v1/friendly/future/copy-trade/lead-data/positions?portfolioId=${PID}"
STATE="$HOME/hooks/state/aoying-positions.json"
UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
NOW_BJ="$(TZ=Asia/Shanghai date '+%Y-%m-%d %H:%M:%S')"

# Fetch current open positions from Binance's public copy-trading feed.
RESP="$(curl --fail --silent --show-error --max-time 10 \
  -H "User-Agent: $UA" \
  -H "Accept: application/json" \
  -H "Origin: https://www.binance.com" \
  -H "Referer: https://www.binance.com/en/copy-trading/lead-details/${PID}" \
  "$URL" 2>/tmp/aoying-curl-err.txt)" || {
    log "fetch_failed" "$(jq -nc --arg e "$(head -c 200 /tmp/aoying-curl-err.txt)" '{error:$e}')"
    silent "fetch_failed" '{"source":"binance-positions"}'
    exit 0
  }

CODE="$(printf '%s' "$RESP" | jq -r '.code // "null"')"
if [ "$CODE" != "000000" ]; then
  log "bad_code" "$(jq -nc --arg c "$CODE" '{code:$c}')"
  silent "bad_code" "$(jq -nc --arg c "$CODE" '{code:$c}')"
  exit 0
fi

# Normalize: identity = symbol+side+amount (mark price / unrealized PnL drift is ignored).
CUR="$(printf '%s' "$RESP" | jq -c '
  [ (.data // [])[]
    | { symbol: (.symbol // ""),
        side: (.positionSide // ""),
        amount: ((.positionAmount // "0") | tostring),
        entry: ((.entryPrice // .breakEvenPrice // "") | tostring),
        notional: ((.notionalValue // "") | tostring),
        upnl: ((.unrealizedProfit // "") | tostring),
        leverage: ((.leverage // "") | tostring) }
    | select(.symbol != "" and ((.amount | tonumber? // 0) != 0 or (.notional | tonumber? // 0) != 0))
  ] | sort_by(.symbol + .side)')"
COUNT="$(printf '%s' "$CUR" | jq 'length')"
log "observation" "$(jq -nc --argjson n "$COUNT" --arg t "$NOW_BJ" '{positions:$n, at_bj:$t}')"

# First run ever: establish baseline, stay silent.
if [ ! -f "$STATE" ]; then
  if [ "${HATCH_HOOK_DRY_RUN:-0}" != "1" ]; then
    printf '%s\n' "$CUR" > "$STATE"
  fi
  silent "baseline_initialized" "$(jq -nc --argjson n "$COUNT" '{positions:$n}')"
  exit 0
fi

PREV="$(cat "$STATE")"

# Identity projection for comparison (amount rounded to 6dp to avoid float noise).
proj() { printf '%s' "$1" | jq -c '[ .[] | {k: (.symbol + "|" + .side), amt: ((.amount | tonumber? // 0) * 1000000 | round)} ] | sort_by(.k)'; }
if [ "$(proj "$CUR")" = "$(proj "$PREV")" ]; then
  silent "no_change" "$(jq -nc --argjson n "$COUNT" '{positions:$n}')"
  exit 0
fi

# Build diff: opened / closed / changed (same symbol+side, amount changed).
DIFF="$(jq -nc --argjson prev "$PREV" --argjson cur "$CUR" '
  def key: (.symbol + "|" + .side);
  def idx: map({(key): .}) | add // {};
  ($prev | idx) as $p | ($cur | idx) as $c
  | { opened:  [ $c | to_entries[] | select($p[.key] == null) | .value ],
      closed:  [ $p | to_entries[] | select($c[.key] == null) | .value ],
      changed: [ $c | to_entries[] | select($p[.key] != null)
                 | select( ((.value.amount|tonumber?//0) - ($p[.key].amount|tonumber?//0)) != 0 )
                 | {symbol: .value.symbol, side: .value.side,
                    amount_before: $p[.key].amount, amount_after: .value.amount,
                    entry: .value.entry, notional: .value.notional,
                    upnl: .value.upnl, leverage: .value.leverage} ] }')"

if [ "${HATCH_HOOK_DRY_RUN:-0}" != "1" ]; then
  printf '%s\n' "$CUR" > "$STATE"
fi

PAYLOAD="$(jq -nc --argjson d "$DIFF" --arg t "$NOW_BJ" --arg src "https://www.binance.com/zh-CN/copy-trading/lead-details?portfolioId=5075281354358777856" '
  {at_bj: $t, source: $src, opened: $d.opened, closed: $d.closed, changed: $d.changed}')"
wake "positions_changed" "$PAYLOAD"
