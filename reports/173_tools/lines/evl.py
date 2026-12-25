"""python evl.py SEASON(27|26) LAG [LAG ...]"""
import glob, pickle, sys, collections, datetime
sys.path.insert(0, "/tmp/claude-0/s/591621585521/scratchpad/pylib")
import numpy as np
from scipy.special import ndtri
S = sys.argv[1]; EV = "/tmp/claude-0/s/591621585521/scratchpad/night/espn/dl/"; RULES = [(.98, .01, .90, .985), (.99, .005, .95, .995)]
import re
RXL = re.compile(r"\(([+-]?\d+(?:\.\d+)?)\)\s*$")
mk = {m[13]: m for m in pickle.load(open(f"mk_cbb{S}.pkl", "rb"))}
ES = {e["id"]: e for e in pickle.load(open(EV + f"es_cbb{S}.pkl", "rb"))}
G = {r["slug"]: (r["gid"], r["home0"], r["day"]) for r in pickle.load(open(EV + f"r2_cbb{S}.pkl", "rb"))}
def fix(m):
    """the sign in the field `line` was wrong in Nov 2025: the question has the right one"""
    if m[4] != "spreads": return m
    g = RXL.search(m[12] or ""); return m[:5] + ((float(g.group(1)) if g else None),) + m[6:]
mk = {k: fix(m) for k, m in mk.items()}
MD = {k: pickle.load(open(f"model_{k}.pkl", "rb")) for k in ("spread", "total")}; why = collections.Counter(); Q = []
for f in sorted(glob.glob(f"tr{S}/*.pkl")):
    for s, a in pickle.load(open(f, "rb")).items():
        m = mk[s]
        if a is None or not len(a): why["no in-play trades"] += 1; continue
        if m[0] not in G: why["game not matched"] += 1; continue
        gid, home0, day = G[m[0]]; e = ES[gid]; P = e["plays"]; P = P[np.argsort(P[:, 0], kind="stable")]; w = P[np.isfinite(P[:, 1]), 1]
        if len(P) < 50 or not len(w) or m[5] is None: why["no plays"] += 1; continue
        a = a[np.argsort(a[:, 0], kind="stable")]; side = np.where(a[:, 1] > 0, a[:, 2], 1 - a[:, 2]).astype(int); px = np.where(a[:, 1] > 0, a[:, 4], 1 - a[:, 4]); k = (px >= .895) & (px <= .996) & (a[:, 0] <= P[-1, 0] + 60) & (a[:, 0] > P[0, 0] + 300)
        kind = "spread" if m[4] == "spreads" else "total"; win = 0 if m[7][0] == "1" else 1
        fin = (e["hs"] - e["as_"], e["hs"] + e["as_"])
        if kind == "spread":
            if m[6][0] not in (m[11] or []): why["team?"] += 1; continue
            hs = home0 if m[6][0] == m[11][0] else not home0; real = 0 if (fin[0] if hs else -fin[0]) + m[5] > 0 else 1
        else:
            hs = None; real = 0 if fin[1] > m[5] else 1
        if real != win: why["result differs"] += 1; continue
        why["ok " + kind] += 1
        if k.any(): Q.append((s, kind, day, m[0], win, hs, float(m[5]), ndtri(np.clip(w[0], .003, .997)), P, a[k, 0], side[k], px[k], a[k, 3], m[9], a[k, 5]))
print(S, dict(why), "markets with prints at 0.90-0.995:", len(Q))
def chances(lag):
    X = {"spread": [], "total": []}; ref = {"spread": [], "total": []}
    for i, q in enumerate(Q):
        s, kind, day, ev, win, hs, line, st, P, t, side, px, sz, vol, who = q; j = np.searchsorted(P[:, 0], t - lag, side="right") - 1; good = j >= 0; j = np.maximum(j, 0); per = P[j, 4]; left = np.where(per <= 2, (2 - per) * 1200 + P[j, 5], P[j, 5]); ot = per > 2; H, A = P[j, 2], P[j, 3]
        if kind == "spread":
            # outcome 0 wins when margin(team0) + line > 0.  home team 0: home margin > -line -> d = m + line.   away team 0: home margin < line -> 1 - P(home margin > line): d = m - line
            d = (H - A) + line if hs else (H - A) - line; X[kind].append(np.column_stack([d, left, np.full(len(t), st), H - A, ot]))
        else:
            el = np.where(ot, 2400 + (per - 2) * 300 - left, 2400 - left); tot = H + A; X[kind].append(np.column_stack([tot - line, left, tot / np.maximum(el, 60) * 60, np.abs(H - A), ot]))
        ref[kind].append((i, good))
    out = {}
    for kind in X:
        if not X[kind]: continue
        p = MD[kind].predict_proba(np.concatenate(X[kind]))[:, 1]; o = 0
        for (i, good) in ref[kind]:
            n = len(good); pr = p[o:o + n]; o += n; q = Q[i]; p0 = pr if (kind == "total" or q[5]) else 1 - pr; out[i] = np.where(good, np.where(q[10] == 0, p0, 1 - p0), 0.)
    return out
def show(name, o):
    if not o: print(f"{name:30s} 0"); return
    e = np.array([z[2] for z in o]); lost = sum(1 - z[3] for z in o); days = len({z[1] for z in o})
    byd = collections.defaultdict(float); [byd.__setitem__(z[5], byd[z[5]] + z[2]) for z in o]; g = np.array(list(byd.values())); tc = g.sum() / (np.sqrt(((g - g.mean()) ** 2).sum()) + 1e-9)
    print(f"{name:30s} {len(o):5d} bets in {len(byd)} games, {lost:3.0f} lost ({100*lost/len(o):.1f}%), price {np.mean([z[4] for z in o]):.3f} | {100*e.mean():+.2f} c t {e.mean()/(e.std()/len(e)**.5+1e-12):+.1f} (by game {tc:+.1f}) | $ {sum(z[6] for z in o):+7.1f} at <= 100 shares ({np.mean([z[7] for z in o]):.0f} on average) in {days} days")
if __name__ == "__main__":
  for lag in [float(x) for x in sys.argv[2:]]:
    C = chances(lag); O = []; O2 = {5: [], 20: [], 60: []}
    for i, p_ in C.items():
        s, kind, day, ev, win, hs, line, st, P, t, side, px, sz, vol, who = Q[i]; fee = .05 * px * (1 - px); g = np.zeros(len(t), bool)
        for need, edge, lo, hi in RULES: g |= (p_ >= need) & (px >= lo - 1e-9) & (px <= hi + 1e-9) & (p_ - px - fee >= edge - 1e-9)
        k = np.nonzero(g)[0]
        if not len(k): continue
        def bet(k):
            z = k[0]; won = side[z] == win; m = k[side[k] == side[z]]; d = np.diff(np.r_[0, np.minimum(np.cumsum(sz[m]), 100)]); return (kind, day, won - px[z] - fee[z], won, px[z], ev, d.sum() * won - (d * (px[m] + fee[m])).sum(), d.sum(), t[z], side[z], line, p_[z], s)
        O.append(bet(k))
        for w in O2:
            k2 = k[(t[k] >= t[k[0]] + w) & (who[k] != who[k[0]])]
            if len(k2): O2[w].append(bet(k2))
    print(f"--- season {S}, LAG {lag:.0f} s"); show("all", O)
    for kind in ("spread", "total"): show("  " + kind, [z for z in O if z[0] == kind])
    show("  Over", [z for z in O if z[0] == "total" and z[9] == 0]); show("  Under", [z for z in O if z[0] == "total" and z[9] == 1])
    for w in O2: show(f"another buyer >= {w} s later", O2[w])
    for mo in sorted({z[1][:7] for z in O}): show("   " + mo, [z for z in O if z[1][:7] == mo]); show("       2nd buyer 5 s", [z for z in O2[5] if z[1][:7] == mo])
    seen, F = set(), []
    for z in sorted(O, key=lambda z: z[8]):
        if (z[5], z[0]) not in seen: seen.add((z[5], z[0])); F.append(z)
    show("one a game and kind", F)
    if lag == 60: pickle.dump((O, O2), open(f"bets_{S}.pkl", "wb"))
