import json, statistics, sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

BASE_DIR = Path(__file__).resolve().parent
with open(BASE_DIR / "bt_results.json", encoding="utf-8") as f:
    d = json.load(f)
R = d["results"]; N = len(R)
print(f"N simulated = {N}, excluded = {d['excluded']}")

TP = [0.003, 0.005, 0.01, 0.02]; LEV = [3, 5, 10, 20]

def agg(key):
    outs = [r["outcomes"][key] for r in R]
    wins = sum(1 for o in outs if o["gross_pct"] > 0)
    wins_net = sum(1 for o in outs if o["net_pct"] > 0)
    liqs = sum(1 for o in outs if o["kind"] == "liq")
    tps = sum(1 for o in outs if o["kind"] == "tp")
    return dict(win=wins / N * 100, win_net=wins_net / N * 100,
                avg=sum(o["gross_pct"] for o in outs) / N,
                avg_net=sum(o["net_pct"] for o in outs) / N,
                tot=sum(o["gross_pct"] for o in outs),
                tot_net=sum(o["net_pct"] for o in outs),
                liqs=liqs, tps=tps)

print("\n=== 主表: 止盈档 x 杠杆 (保证金口径, 每笔等额保证金) ===")
for X in TP:
    for L in LEV:
        a = agg(f"X{X}_L{L}")
        print(f"TP+{X*100:.1f}% L{L:>2}: 胜率 {a['win']:.1f}% (扣费 {a['win_net']:.1f}%) | 平均 {a['avg']:+.2f}% (扣费 {a['avg_net']:+.2f}%) | 总计 {a['tot']:+.0f}% (扣费 {a['tot_net']:+.0f}%) | 爆仓 {a['liqs']} 笔, 止盈 {a['tps']} 笔")
    # actual leverage column (per-segment own L)
    outs = [r["outcomes"][f"X{X}_L{r['leverage_actual']}"] for r in R]
    wins = sum(1 for o in outs if o["gross_pct"] > 0); wins_net = sum(1 for o in outs if o["net_pct"] > 0)
    liqs = sum(1 for o in outs if o["kind"] == "liq"); tps = sum(1 for o in outs if o["kind"] == "tp")
    print(f"TP+{X*100:.1f}% L实际: 胜率 {wins/N*100:.1f}% (扣费 {wins_net/N*100:.1f}%) | 平均 {sum(o['gross_pct'] for o in outs)/N:+.2f}% (扣费 {sum(o['net_pct'] for o in outs)/N:+.2f}%) | 总计 {sum(o['gross_pct'] for o in outs):+.0f}% (扣费 {sum(o['net_pct'] for o in outs):+.0f}%) | 爆仓 {liqs} 笔, 止盈 {tps} 笔")

print("\n=== 诊断1: 无杠杆时摸到止盈的笔, 在各杠杆下先爆仓的数量 ===")
for X in TP:
    touched = [r for r in R if r["mfe_pct"] >= X * 100]
    line = f"TP+{X*100:.1f}%: 摸到 {len(touched)} 笔;"
    for L in [5, 10, 20]:
        n = sum(1 for r in touched if r["outcomes"][f"X{X}_L{L}"]["kind"] == "liq")
        line += f" L{L} 先爆仓 {n} 笔;"
    n_act = sum(1 for r in touched if r["outcomes"][f"X{X}_L{r['leverage_actual']}"]["kind"] == "liq")
    line += f" L实际 先爆仓 {n_act} 笔"
    print(line)

print("\n=== 诊断2: 他36笔亏损单的最大不利浮亏 (MAE, 价格口径) ===")
losers = [r for r in R if r["pnl"] < 0]
print("模拟样本内亏损单数:", len(losers))
maes = sorted(r["mae_pct"] for r in losers)
print(f"MAE 中位 {statistics.median(maes):.2f}% | >=5%: {sum(1 for m in maes if m>=5)} 笔 | >=10%: {sum(1 for m in maes if m>=10)} 笔 | >=2%: {sum(1 for m in maes if m>=2)} 笔 | 最大 {max(maes):.2f}%")
print("MAE 分布:", [f"{m:.1f}" for m in maes])

print("\n=== 对照: 他本人 (实际杠杆, 保证金口径) ===")
own = [r["price_ret_pct"] * r["leverage_actual"] for r in R]
wins = sum(1 for r in R if r["pnl"] > 0)
print(f"胜率 {wins/N*100:.1f}% ({wins}/{N}) | 平均每笔保证金收益 {sum(own)/N:+.2f}% | 等额保证金总计 {sum(own):+.0f}% | 最大单笔保证金亏损 {min(own):.1f}% | 最大单笔保证金盈利 {max(own):+.1f}%")
roi = [r["roi_api"] * 100 for r in R if r["roi_api"] is not None]
print(f"币安接口 roi 字段校验: 平均 {sum(roi)/len(roi):+.2f}%/笔, 最小 {min(roi):.1f}%, 与上面自算口径对照")
worst = sorted(R, key=lambda r: r["price_ret_pct"] * r["leverage_actual"])[:5]
for r in worst:
    print(f"  最差: {r['symbol']} {r['side']} L{r['leverage_actual']} 价格收益 {r['price_ret_pct']:+.2f}% -> 保证金 {r['price_ret_pct']*r['leverage_actual']:+.1f}% (实际盈亏 {r['pnl']:+.0f} U, MAE {r['mae_pct']:.1f}%)")
