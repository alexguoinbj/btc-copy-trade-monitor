import json, time, urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

PID = "5075281354358777856"
URL = "https://www.binance.com/bapi/futures/v1/friendly/future/copy-trade/lead-portfolio/position-history"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

def fetch_page(page, start_ms, end_ms):
    body = json.dumps({
        "portfolioId": PID, "startTime": start_ms, "endTime": end_ms,
        "pageNumber": page, "pageSize": 50,
    }).encode()
    req = urllib.request.Request(URL, data=body, method="POST", headers={
        "User-Agent": UA, "Accept": "application/json",
        "Content-Type": "application/json", "clienttype": "web",
        "Origin": "https://www.binance.com",
        "Referer": f"https://www.binance.com/zh-CN/copy-trading/lead-details/{PID}",
    })
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode())

start_ms = int(time.mktime(time.strptime("2026-08-01", "%Y-%m-%d"))) * 1000
end_ms = int(time.time() * 1000)
all_segs = {}
page = 1
while True:
    resp = fetch_page(page, start_ms, end_ms)
    if resp.get("code") == "11012005":
        time.sleep(6); resp = fetch_page(page, start_ms, end_ms)
    if resp.get("code") != "000000":
        print("bad code", resp.get("code")); break
    data = resp.get("data") or {}
    lst = data.get("list") or []
    total = data.get("total")
    for s in lst:
        all_segs[str(s.get("id"))] = s
    print(f"page {page}: got {len(lst)}, total field={total}, accumulated {len(all_segs)}")
    if not lst or (total is not None and len(all_segs) >= total):
        break
    page += 1
    if page > 20: break
    time.sleep(0.4)

segs = sorted(all_segs.values(), key=lambda s: s.get("opened") or 0)
with open(BASE_DIR / "segments_raw.json", "w", encoding="utf-8") as f:
    json.dump(segs, f, ensure_ascii=False)
print("saved", len(segs))
if segs:
    print("keys:", sorted(segs[0].keys()))
    from datetime import datetime, timezone, timedelta
    BJ = timezone(timedelta(hours=8))
    for s in segs[:2] + segs[-2:]:
        print(datetime.fromtimestamp(s["opened"]/1000, BJ), s["symbol"], s["side"],
              "lev=", s.get("leverage"), "status=", s.get("status"),
              "avgCost=", s.get("avgCost"), "avgClose=", s.get("avgClosePrice"),
              "pnl=", s.get("closingPnl"), "roi=", s.get("roi"))
