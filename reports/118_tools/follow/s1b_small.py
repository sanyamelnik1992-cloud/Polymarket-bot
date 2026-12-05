import json, numpy as np, datetime as dt
from scipy import stats
pool = json.load(open("pool.json")); ser = json.load(open("pnl_compact.json")); DAY = 86400
U = lambda y, m, d: int(dt.datetime(y, m, d, tzinfo=dt.timezone.utc).timestamp())
W = {}
for w, pts in ser.items():
    if not pts or len(pts) < 30: continue
    a = np.array([[x[0], x[2] if x[2] is not None else (x[1] or 0.0), x[4] if x[4] is not None else (x[3] or 0.0)] for x in pts], float)
    W[w] = (a[:, 0], a[:, 1], a[:, 2])
def at(t, a, x):
    i = np.searchsorted(t, x, side="right") - 1
    return a[i] if i >= 0 else 0.0
def feat(w, t0, e_days=120, t_days=80):
    t, pn, vo = W[w]; es, te = t0 - e_days * DAY, t0 + t_days * DAY
    if t[-1] < te - 3 * DAY or t[0] > t0 - 60 * DAY: return None
    m = (t > es) & (t <= t0)
    if m.sum() < 20: return None
    dpn = np.diff(pn[m]); dvo = np.diff(vo[m])
    gE = at(t, pn, t0) - at(t, pn, es); vE = at(t, vo, t0) - at(t, vo, es); gT = at(t, pn, te) - at(t, pn, t0); vT = at(t, vo, te) - at(t, vo, t0)
    return dict(w=w, gE=gE, vE=vE, gT=gT, vT=vT, act=int((dvo > 1).sum()), sh=dpn.mean() / dpn.std() if dpn.std() > 0 else 0.0, roiE=gE / vE if vE > 0 else 0.0)
def block(rows, lab):
    n = len(rows)
    if n < 40: print(lab, "n=%d too few" % n); return
    rs = sorted(rows, key=lambda r: r["sh"]); q = n // 5
    lo, hi = rs[:q], rs[-q:]
    mg = lambda s: 100 * sum(r["gT"] for r in s) / max(1, sum(r["vT"] for r in s))
    med = lambda s: 100 * np.median([r["gT"] / r["vT"] for r in s])
    rho = stats.spearmanr([r["sh"] for r in rows], [r["gT"] / r["vT"] for r in rows])
    print("%-34s n=%4d pool margin_T %+5.2f%% | Sharpe-q5 margin %+5.2f%% (median %+5.2f%%, win share %.2f) vs q1 margin %+5.2f%% (median %+5.2f%%, win share %.2f) | Spearman %+.3f p=%.3f" % (lab, n, mg(rows), mg(hi), med(hi), np.mean([r["gT"] > 0 for r in hi]), mg(lo), med(lo), np.mean([r["gT"] > 0 for r in lo]), rho[0], rho[1]))
inall = {w for w, e in pool.items() if any(k.endswith("_all") for k in e["boards"])}
def cats(w): return {k.rsplit("_", 1)[0] for k in pool[w]["boards"] if k.endswith("_all")}
for name, t0 in (("Jun1", U(2026, 6, 1)), ("Aug1", U(2026, 8, 1)), ("Sep15", U(2026, 9, 15))):
    R = [f for w in W if w in inall for f in [feat(w, t0)] if f and f["vE"] >= 20000 and f["act"] >= 30 and f["vT"] >= 5000]
    print("== split", name)
    block([r for r in R if r["vE"] < 3e5], "turnover E < $0.3M (retail-size)")
    block([r for r in R if 3e5 <= r["vE"] < 3e6], "turnover E $0.3-3M")
    block([r for r in R if r["vE"] >= 3e6], "turnover E >= $3M (machines)")
    for c in ("politics", "sports", "economics", "finance", "culture"):
        block([r for r in R if c in cats(r["w"]) and "crypto" not in cats(r["w"])], "board %s (no crypto)" % c)
    # how does the pool compare in the SELECTION period itself (hindsight marker)?
    print("   pool margin in the early (selection) window %+.2f%% vs test window %+.2f%%" % (100 * sum(r["gE"] for r in R) / sum(r["vE"] for r in R), 100 * sum(r["gT"] for r in R) / sum(r["vT"] for r in R)))
