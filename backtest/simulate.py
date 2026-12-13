import json, time, urllib.request, urllib.parse, statistics
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
with open(BASE_DIR / "segments_raw.json", encoding="utf-8") as f:
    segs = json.load(f)

def fetch_klines(symbol, start_ms, end_ms):
    bars = []
    cur = start_ms
    while cur <= end_ms:
        qs = urllib.parse.urlencode({"symbol": symbol, "interval": "1m",
                                     "startTime": cur, "endTime": end_ms, "limit": 1500})
        req = urllib.request.Request(f"https://www.binance.com/fapi/v1/klines?{qs}",
                                     headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                chunk = json.loads(r.read().decode())
        except Exception as e:
            print("kline fail", symbol, e); return bars
        if not chunk:
            break
        bars.extend(chunk)
        if len(chunk) < 1500:
            break
        cur = chunk[-1][0] + 60000
        time.sleep(0.15)
    return bars

TP_TIERS = [0.003, 0.005, 0.01, 0.02]
LEV_TIERS = [3, 5, 10, 20]

def simulate(fav, adv, price_ret, X, L):
    liq_line = 1.0 / L - 0.005
    for f, a in zip(fav, adv):
        if a >= liq_line:
            return ("liq", -100.0)
        if f >= X:
            return ("tp", X * L * 100.0)
    m = price_ret * L * 100.0
    if m <= -100.0:
        return ("liq", -100.0)
    return ("hold", m)

results = []
excluded = []
for i, s in enumerate(segs):
    sym = s["symbol"]; entry = float(s["avgCost"]); exitp = float(s["avgClosePrice"])
    side = s["side"]; opened = int(s["opened"]); closed = int(s["closed"])
    bars = fetch_klines(sym, opened, closed)
    if len(bars) < 2:
        excluded.append({"symbol": sym, "opened": opened, "bars": len(bars)})
        continue
    fav, adv = [], []
    for b in bars:
        hi, lo = float(b[2]), float(b[3])
        if side == "Long":
            fav.append(hi / entry - 1); adv.append(1 - lo / entry)
        else:
            fav.append(1 - lo / entry); adv.append(hi / entry - 1)
    price_ret = (exitp / entry - 1) if side == "Long" else (1 - exitp / entry)
    L_act = int(s["leverage"])
    rec = {"id": str(s["id"]), "symbol": sym, "side": side,
           "opened": opened, "closed": closed,
           "hold_h": round((closed - opened) / 3600000, 2),
           "entry": entry, "exit": exitp, "pnl": float(s["closingPnl"]),
           "roi_api": float(s["roi"]) if s.get("roi") is not None else None,
           "leverage_actual": L_act,
           "price_ret_pct": round(price_ret * 100, 4),
           "mfe_pct": round(max(fav) * 100, 4), "mae_pct": round(max(adv) * 100, 4),
           "outcomes": {}}
    for X in TP_TIERS:
        for L in LEV_TIERS + [L_act]:
            kind, gross = simulate(fav, adv, price_ret, X, L)
            fee = 0.0 if kind == "liq" else 0.1 * L
            rec["outcomes"][f"X{X}_L{L}"] = {"kind": kind,
                                             "gross_pct": round(gross, 3),
                                             "net_pct": round(gross - fee, 3)}
    results.append(rec)
    if (i + 1) % 20 == 0:
        print(f"{i+1}/{len(segs)} done")

with open(BASE_DIR / "bt_results.json", "w", encoding="utf-8") as f:
    json.dump({"results": results, "excluded": excluded}, f, ensure_ascii=False)
print("simulated:", len(results), "excluded:", excluded)
