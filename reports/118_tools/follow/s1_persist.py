"""S1: wallet-level persistence from the exchange's daily PnL series (walk-forward splits) + selection list for S2."""
import json, sys, numpy as np, datetime as dt, random
from scipy import stats
random.seed(11); rng = np.random.default_rng(11)
pool = json.load(open("pool.json")); ser = json.load(open("pnl_compact.json"))
DAY = 86400
def U(y, m, d): return int(dt.datetime(y, m, d, tzinfo=dt.timezone.utc).timestamp())
inall = {w for w, e in pool.items() if any(k.endswith("_all") for k in e["boards"])}
W = {}; vk = "volume_usdc"
for w, pts in ser.items():
    if not pts or len(pts) < 30: continue
    arr = np.array([[x[0], x[2] if x[2] is not None else (x[1] or 0.0), x[4] if x[4] is not None else (x[3] or 0.0)] for x in pts], float)
    W[w] = (arr[:, 0], arr[:, 1], arr[:, 2])
tmax = max(v[0][-1] for v in W.values())
print("pool", len(pool), "in an all-time board", len(inall), "with series", len(W), "last day", dt.datetime.utcfromtimestamp(tmax).date(), "vol key", vk)
def at(t, a, x):
    i = np.searchsorted(t, x, side="right") - 1
    return a[i] if i >= 0 else 0.0
def feat(w, t0, e_days, t_days, min_hist=60):
    t, pn, vo = W[w]
    es, ee, te = t0 - e_days * DAY, t0, t0 + t_days * DAY
    if t[-1] < te - 3 * DAY or t[0] > t0 - min_hist * DAY: return None
    m = (t > es) & (t <= ee)
    if m.sum() < 20: return None
    dpn = np.diff(pn[m]); dvo = np.diff(vo[m])
    gE = at(t, pn, ee) - at(t, pn, es); vE = at(t, vo, ee) - at(t, vo, es)
    gT = at(t, pn, te) - at(t, pn, t0); vT = at(t, vo, te) - at(t, vo, t0)
    sh = dpn.mean() / dpn.std() if dpn.std() > 0 else 0.0
    wk = np.array([dpn[i:i + 7].sum() for i in range(0, len(dpn) - 6, 7)])
    return dict(w=w, gE=gE, vE=vE, gT=gT, vT=vT, act=int((dvo > 1).sum()), sh=sh, wkpos=float((wk > 0).mean()) if len(wk) else 0.0, roiE=gE / vE if vE > 0 else 0.0)
def dec_table(rows, key, nb=5):
    rows = sorted(rows, key=lambda r: r[key]); n = len(rows); out = []
    for b in range(nb):
        s = rows[b * n // nb:(b + 1) * n // nb]
        gT = sum(r["gT"] for r in s); vT = sum(r["vT"] for r in s)
        roi = np.array([r["gT"] / r["vT"] for r in s])
        out.append("  q%d n=%3d  margin_T=%+6.2f%% of turnover  median roi_T=%+6.2f%%  share gT>0=%.2f  sumG_T=$%s" % (b + 1, len(s), 100 * gT / vT if vT else float('nan'), 100 * np.median(roi), np.mean([r["gT"] > 0 for r in s]), format(int(gT), ",")))
    return out
def boot_margin(rows, nb=2000):
    g = np.array([r["gT"] for r in rows]); v = np.array([r["vT"] for r in rows]); n = len(g)
    ms = [g[i].sum() / v[i].sum() for i in (rng.integers(0, n, n) for _ in range(nb))]
    return np.percentile(ms, [5, 95]) * 100
res = {}
splits = [("Jun1", U(2026, 6, 1)), ("Aug1", U(2026, 8, 1)), ("Sep15", U(2026, 9, 15))]
for pool_name, allowed in (("ALL-TIME-BOARD POOL", inall),):
    print("\n==========", pool_name)
    for name, t0 in splits:
        rows = []
        for w in W:
            if w not in allowed: continue
            f = feat(w, t0, 120, 80)
            if f and f["vE"] >= 20000 and f["act"] >= 30 and f["vT"] >= 5000: rows.append(f)
        if len(rows) < 30: print(name, "too few", len(rows)); continue
        sh = [r["sh"] for r in rows]; roiT = [r["gT"] / r["vT"] for r in rows]
        print("\n--- split", name, "E=120d T=80d  eligible n=%d" % len(rows), " pool margin_T=%+.2f%%" % (100 * sum(r['gT'] for r in rows) / sum(r['vT'] for r in rows)))
        print(" Spearman(sharpeE,roiT)=%+.3f p=%.3f | (roiE,roiT)=%+.3f p=%.3f | (gE,gT)=%+.3f p=%.3f" % (*stats.spearmanr(sh, roiT), *stats.spearmanr([r['roiE'] for r in rows], roiT), *stats.spearmanr([r['gE'] for r in rows], [r['gT'] for r in rows])))
        for k in ("sh", "roiE"):
            print(" by quintile of", k, "(q5 = best early)")
            [print(x) for x in dec_table(rows, k)]
        top = sorted(rows, key=lambda r: -r["sh"])[:max(10, len(rows) // 10)]
        print(" top-decile-by-sharpe: n=%d margin_T=%+.2f%%  90%% boot CI of margin %s  share gT>0=%.2f; top3 wallets share of sumG_T=%.2f" % (len(top), 100 * sum(r['gT'] for r in top) / sum(r['vT'] for r in top), np.round(boot_margin(top), 2), np.mean([r['gT'] > 0 for r in top]), sum(sorted([r['gT'] for r in top], reverse=True)[:3]) / max(1, sum(r['gT'] for r in top))))
# selection for S2 (T0 = Aug 1, E = 180d), only wallets that sit in an all-time board
T0 = U(2026, 8, 1)
el = []
for w in W:
    if w not in inall: continue
    f = feat(w, T0, 180, 125, min_hist=90)
    if f and f["vE"] >= 20000 and f["act"] >= 40 and f["gE"] > 0: el.append(f)
el.sort(key=lambda r: -r["sh"])
print("\nS2 eligible (vE>=20k, act>=40d, gE>0, history>=90d):", len(el))
sel = [r["w"] for r in el[:200]]
rest = el[200:]
ctl = [r["w"] for r in random.sample(rest, min(150, len(rest)))]
bot = [r["w"] for r in random.sample(el[-max(50, len(el) // 3):], min(100, max(50, len(el) // 3)))]
json.dump({"sel": sel, "ctl": ctl, "bot": bot, "feat": {r["w"]: r for r in el}}, open("wl_aug1.json", "w"))
print("wl_aug1: sel", len(sel), "ctl", len(ctl), "bot", len(bot))
print("selected top-5 by Sharpe: ", [(r["w"][:8], round(r["sh"], 2), int(r["gE"]), int(r["vE"])) for r in el[:5]])
