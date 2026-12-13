#!/usr/bin/env python3
"""Aoying (allincrypto) Binance copy-trading position-history watcher.

Polls the public lead-portfolio position-history API (closed position
segments with realized PnL) and prints ONE JSON decision line to stdout:

  {"decision": "silent", "reason": "...", "payload": {...}}
  {"decision": "wake",   "reason": "new_closed_segments", "payload": {...}}

State lives in ~/hooks/state/aoying-segments.json. On the first ever run
it seeds the baseline silently. Dry runs (HATCH_HOOK_DRY_RUN=1) never
write state.
"""
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone, timedelta

PID = "5075281354358777856"
URL = "https://www.binance.com/bapi/futures/v1/friendly/future/copy-trade/lead-portfolio/position-history"
STATE = os.path.expanduser("~/hooks/state/aoying-segments.json")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
BJ = timezone(timedelta(hours=8))
DRY = os.environ.get("HATCH_HOOK_DRY_RUN") == "1"


def emit(decision, reason, payload):
    print(json.dumps({"decision": decision, "reason": reason,
                      "payload": payload}, ensure_ascii=False))
    sys.exit(0)


def bj_str(ms):
    if not ms:
        return ""
    return datetime.fromtimestamp(ms / 1000, BJ).strftime("%Y-%m-%d %H:%M:%S")


def fetch_page(page):
    now_ms = int(time.time() * 1000)
    body = json.dumps({
        "portfolioId": PID,
        "startTime": now_ms - 30 * 24 * 3600 * 1000,
        "endTime": now_ms,
        "pageNumber": page,
        "pageSize": 50,
    }).encode()
    req = urllib.request.Request(URL, data=body, method="POST", headers={
        "User-Agent": UA,
        "Accept": "application/json",
        "Content-Type": "application/json",
        "clienttype": "web",
        "Origin": "https://www.binance.com",
        "Referer": f"https://www.binance.com/zh-CN/copy-trading/lead-details/{PID}",
    })
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode())


def fetch_all():
    resp = fetch_page(1)
    if resp.get("code") == "11012005":  # burst rate limit: back off once
        time.sleep(5)
        resp = fetch_page(1)
    return resp


def normalize(seg):
    qty = float(seg.get("maxOpenInterest") or 0)
    cost = float(seg.get("avgCost") or 0)
    return {
        "id": str(seg.get("id")),
        "position_id": str(seg.get("positionId") or ""),
        "symbol": seg.get("symbol") or "",
        "side": seg.get("side") or "",  # Long / Short
        "status": seg.get("status") or "",
        "opened_bj": bj_str(seg.get("opened")),
        "closed_bj": bj_str(seg.get("closed")),
        "avg_cost": seg.get("avgCost"),
        "avg_close_price": seg.get("avgClosePrice"),
        "closing_pnl": seg.get("closingPnl"),
        "max_open_interest": seg.get("maxOpenInterest"),
        "closed_volume": seg.get("closedVolume"),
        "notional_approx": round(qty * cost, 2),
        "leverage": seg.get("leverage"),
        "roi": seg.get("roi"),
    }


def main():
    try:
        resp = fetch_all()
    except Exception as e:  # network / HTTP failure: stay silent, retry next poll
        emit("silent", "fetch_failed", {"error": str(e)[:200]})

    if resp.get("code") != "000000":
        emit("silent", "bad_code", {"code": resp.get("code")})

    data = resp.get("data") or {}
    cur = [normalize(s) for s in (data.get("list") or []) if s.get("symbol")]
    cur.sort(key=lambda s: s["closed_bj"])

    if not os.path.exists(STATE):
        if not DRY:
            os.makedirs(os.path.dirname(STATE), exist_ok=True)
            with open(STATE, "w", encoding="utf-8") as f:
                json.dump({"segments": cur}, f, ensure_ascii=False)
        emit("silent", "baseline_initialized", {"segments": len(cur)})

    with open(STATE, encoding="utf-8") as f:
        prev = json.load(f)
    prev_ids = {s["id"] for s in prev.get("segments", [])}
    new = [s for s in cur if s["id"] not in prev_ids]

    merged = (prev.get("segments", []) + new)[-200:]
    if not DRY:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        with open(STATE, "w", encoding="utf-8") as f:
            json.dump({"segments": merged}, f, ensure_ascii=False)

    if not new:
        emit("silent", "no_change", {"segments": len(cur)})

    emit("wake", "new_closed_segments", {
        "at_bj": datetime.now(BJ).strftime("%Y-%m-%d %H:%M:%S"),
        "source": "https://www.binance.com/zh-CN/copy-trading/lead-details?portfolioId=" + PID,
        "new_segments": new,
    })


if __name__ == "__main__":
    main()
