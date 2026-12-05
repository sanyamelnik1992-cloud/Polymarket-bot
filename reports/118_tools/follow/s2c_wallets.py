import json, numpy as np, collections
from scipy import stats
E = json.load(open("follow_aug1.json")); WS = json.load(open("wstat_aug1.json"))["wstat"]; pool = json.load(open("pool.json")); F = json.load(open("wl_aug1.json"))["feat"]
rng = np.random.default_rng(5)
def edge(e, d=120, slip=0.01):
    r = e.get("res");
    if not r or r.get("win") is None: return None
    f = e["fill"].get(str(d))
    if not f: return None
    po = 1.0 if r["win"] == e["oi"] else (0.5 if r["win"] == -1 else 0.0)
    fs = r.get("fs"); fee = 0.0
    if r.get("fees") and isinstance(fs, dict): fee = (fs.get("rate") or 0) * (f[1] * (1 - f[1])) ** (fs.get("exponent") or 1)
    return po - (f[1] + slip) - fee
byw = collections.defaultdict(list)
for e in E:
    x = edge(e)
    if x is not None: byw[e["w"]].append(100 * x)
rows = []
for w, v in byw.items():
    if len(v) >= 15: rows.append((w, np.mean(v), len(v), WS[w]["g"], WS[w]["taker_share"], F[w]["sh"], F[w]["gT"] / max(1, F[w]["vT"]), F[w]["roiE"], pool[w]["name"] or w))
print("wallets with >=15 resolved followed entries:", len(rows), "of", len(WS))
for g in ("sel", "ctl", "bot"):
    r = [x for x in rows if x[3] == g]
    if len(r) > 3:
        m = np.array([x[1] for x in r])
        print("  %s: n wallets %d, equal-weight mean follow edge %+.2fc (wallet-level SE %.2f), wallets with edge>0: %d of %d, median %+.2fc" % (g, len(r), m.mean(), m.std(ddof=1) / np.sqrt(len(m)), (m > 0).sum(), len(m), np.median(m)))
a = np.array([x[1] for x in rows])
print("Spearman follow edge vs leader's own test-window margin roiT: %+.3f (p=%.2f) | vs early Sharpe %+.3f (p=%.2f) | vs taker share %+.3f (p=%.2f) | vs early roiE %+.3f (p=%.2f)" % (*stats.spearmanr(a, [x[6] for x in rows]), *stats.spearmanr(a, [x[5] for x in rows]), *stats.spearmanr(a, [x[4] for x in rows]), *stats.spearmanr(a, [x[7] for x in rows])))
tk = [x[1] for x in rows if x[4] >= 0.5]; mk = [x[1] for x in rows if x[4] < 0.5]
print("taker-type wallets (share>=0.5): n=%d mean %+.2fc | maker-type: n=%d mean %+.2fc" % (len(tk), np.mean(tk) if tk else float('nan'), len(mk), np.mean(mk)))
hi = [x for x in rows if x[6] > 0.05]; lo = [x for x in rows if x[6] <= 0.05]
print("leaders with test margin > 5%% of turnover: n=%d, follower edge %+.2fc | others: n=%d, follower edge %+.2fc" % (len(hi), np.mean([x[1] for x in hi]), len(lo), np.mean([x[1] for x in lo])))
print("top-8 wallets by follower edge (name, n, edge c/sh, taker share, leader margin roiT):")
for x in sorted(rows, key=lambda x: -x[1])[:8]: print("   %-16s n=%3d edge %+6.1fc taker %.2f roiT %+6.1f%% group %s" % (x[8][:16], x[2], x[1], x[4], 100 * x[6], x[3]))
# wallet-cluster bootstrap of the sel mean at 120s
sel_w = [w for w in byw if WS[w]["g"] == "sel"]
def sel_mean(ws): 
    v = [x for w in ws for x in byw[w]]; return np.mean(v)
bs = [sel_mean(list(rng.choice(sel_w, len(sel_w)))) for _ in range(2000)]
print("sel group, entry-weighted follow edge at 120s: %+.2fc, wallet-cluster bootstrap 90%% CI [%+.2f, %+.2f]" % (sel_mean(sel_w), *np.percentile(bs, [5, 95])))
# delays with wallet clustering
for d in (30, 120, 600, 3600):
    v = collections.defaultdict(list)
    for e in E:
        if WS[e["w"]]["g"] != "sel": continue
        x = edge(e, d)
        if x is not None: v[e["w"]].append(100 * x)
    ws = list(v); m = np.mean([x for w in ws for x in v[w]])
    b = [np.mean([x for w in rng.choice(ws, len(ws)) for x in v[w]]) for _ in range(1000)]
    print("  sel delay %5ds: n=%d edge %+.2fc  wallet-bootstrap 90%% CI [%+.2f, %+.2f]" % (d, sum(len(x) for x in v.values()), m, *np.percentile(b, [5, 95])))
# consensus events listing
cons = [e for e in E if e["g"] == "sel" and e.get("k_all", 0) >= 2 and edge(e) is not None]
print("consensus (k_all>=2) entries in sel:", len(cons), "events:", len({e['ev'] or e['slug'] for e in cons}), "mean edge %+.2fc" % (100 * np.mean([edge(e) for e in cons])) if cons else "")
allc = [e for e in E if e.get("k_all", 0) >= 2 and edge(e) is not None]
byev = collections.defaultdict(list)
for e in allc: byev[e["ev"] or e["slug"]].append(100 * edge(e))
evm = np.array([np.mean(v) for v in byev.values()])
print("ALL groups, k_all>=2 (event-level means): events=%d mean %+.2fc, share of events >0: %.2f, median %+.2fc" % (len(evm), evm.mean(), (evm > 0).mean(), np.median(evm)))
