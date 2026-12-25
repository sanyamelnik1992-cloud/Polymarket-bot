"""All college basketball bets of the frozen rule (moneylines men + women, spreads, totals: one a game and kind) through one wallet.
python3 wal.py SEASON   (LAG 60 s; A = the first purchase counts as ours, B = only what another buyer took at least 5 s after the first one)"""
import sys, pickle, importlib.util, collections, time, datetime
sys.argv_ = sys.argv[:]; S = sys.argv[1]; LAG = 60.
import numpy as np
from scipy.special import ndtri
E = "/tmp/claude-0/s/591621585521/scratchpad/night/espn/"
sp = importlib.util.spec_from_file_location("own_fit", E + "own_fit.py"); of = importlib.util.module_from_spec(sp); sp.loader.exec_module(of); M = dict(np.load(E + "dl/own.npz"))
RULES = [(.98, .01, .90, .985), (.99, .005, .95, .995)]
def quals(p, px):
    fee = .05 * px * (1 - px); g = np.zeros(len(px), bool)
    for need, edge, lo, hi in RULES: g |= (p >= need) & (px >= lo - 1e-9) & (px <= hi + 1e-9) & (p - px - fee >= edge - 1e-9)
    return g
B = {"A": [], "B": []}
def add(kind, game, t, side, px, sz, who, g, win, back):
    k = np.nonzero(g)[0]
    if not len(k): return
    for v, kk in (("A", k), ("B", k[(t[k] >= t[k[0]] + 5) & (who[k] != who[k[0]])])):
        if len(kk):
            m = kk[side[kk] == side[kk[0]]]; m = m[t[m] <= t[m[0]] + 1800]; n = np.minimum(np.cumsum(sz[m]), 1000); d = np.diff(np.r_[0, n]); c = (d * (px[m] + .05 * px[m] * (1 - px[m]))).sum(); B[v].append((t[kk[0]], back, c / d.sum(), d.sum(), float(side[kk[0]] == win), kind, game, px[kk[0]]))
for lg, f in (("men", f"r2_cbb{S}.pkl"), ("women", f"r2_wbb{S}.pkl")):
    for r in pickle.load(open(E + "dl/" + f, "rb")):
        sgn = 1 if r["home0"] else -1; p0 = float(np.clip(r["ph"][0] if r["home0"] else 1 - r["ph"][0], .003, .997)); x = of.chance(M, sgn * r["mar"], r["left"], ndtri(p0)); o = x if r["home0"] else 1 - x
        j = np.searchsorted(r["w"], r["t"] - LAG, side="right") - 1; ok = (j >= 0) & (r["t"] < r["w"][-1] + 60); j = np.maximum(j, 0); a, b = r["ph"][j], o[j]; p = np.where(r["side"] == 0, np.minimum(a, b), np.minimum(1 - a, 1 - b))
        add("moneyline " + lg, r["slug"], r["t"], r["side"], r["px"], r["sz"], r["who"], ok & quals(p, r["px"]), r["win"], r["closed"] or r["w"][-1] + 2 * 3600)
sys.argv = ["evl.py", S]; sp = importlib.util.spec_from_file_location("evl", "evl.py"); ev = importlib.util.module_from_spec(sp); sp.loader.exec_module(ev)
ts = lambda s: datetime.datetime.fromisoformat(s.replace("Z", "+00:00").replace(" ", "T")).timestamp()
first = {}
for i, p_ in ev.chances(LAG).items():
    s, kind, day, evn, win, hs, line, st, P, t, side, px, sz, vol, who = ev.Q[i]; g = quals(p_, px); add(kind, evn + "|" + kind + "|" + s, t, side, px, sz, who, g, win, ts(ev.mk[s][2]) if ev.mk[s][2] else P[-1, 0] + 7200)
for v in B:                                                            # one line a game and kind: the first one
    seen, out = set(), []
    for b in sorted(B[v], key=lambda b: b[0]):
        k = tuple(b[6].split("|")[:2]) if "|" in b[6] else b[6]
        if k in seen: continue
        seen.add(k); out.append(b)
    B[v] = out
pickle.dump(B, open(f"wal_{S}.pkl", "wb"))
def run(bets, start, frac, cap):
    cash, held, eq, peak, dd, n, lost, day0, usd = start, [], start, start, 0., 0, 0, None, 0.; path = {}
    for t, back, c, sh, pay, kind, game, px in bets:
        for h in [h for h in held if h[0] <= t]: cash += h[1]; held.remove(h)
        eq = cash + sum(h[2] for h in held); k = np.floor(min(sh, cap, frac * eq / c, cash / c))
        if k < 1 or k * c < 1.05: continue
        cash -= k * c; held.append((back, k * pay, k * c)); n += 1; lost += pay == 0; usd += k * (pay - c); w = start + usd; peak = max(peak, w); dd = min(dd, w - peak); path[time.strftime("%Y-%m", time.gmtime(t))] = round(w)
    return start + usd, n, lost, dd, path
if __name__ == "__main__":
    for v, name in (("A", "first purchase = ours (upper bound)"), ("B", "what another buyer took >= 5 s later")):
        b = B[v]; days = (b[-1][0] - b[0][0]) / 86400; c = collections.Counter(x[5] for x in b); print(f"== season {S}: {name}: {len(b)} bets, {sum(x[4]==0 for x in b)} lost, {days:.0f} days", dict(c))
        for k in c: q = [x for x in b if x[5] == k]; print(f"     {k:16s} {len(q):5d} bets {sum(x[4]==0 for x in q):3d} lost, {100*np.mean([x[4]-x[2] for x in q]):+.2f} c a share, median {np.median([x[3] for x in q]):.0f} shares on offer")
        for start, frac, cap in ((300, .05, 100), (300, .10, 100), (1000, .05, 100), (1000, .05, 300), (3000, .05, 300)):
            w, n, l, dd, path = run(b, start, frac, cap); print(f"   wallet ${start}, {100*frac:.0f}% a bet, <= {cap} shares: ${w:.0f} after {days:.0f} days = {(w-start)/days:+.2f} $ a day, {n} bets {l} lost, deepest drawdown {dd:.0f} | {path}")
