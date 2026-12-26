"""Weather, side "No": a row per rung bought: time, price, dollars, gain, exit time, slug, event, best before, kind (S gone at once / W ms unknown), result held. The same rule as sim.run, but every rung by itself and with the time of the sale."""
import math, glob, pickle, sys, collections, numpy as np
from an import prep
from multiprocessing import Pool
LAD = tuple((p, 5.) for p in (.60, .50, .40, .30, .20, .12)) + ((.06, 10.), (.03, 10.))
def run2(W, lad=LAD, gap=.2, pull=1., sett=1., back=.9, slack=.02, strict=True):
    R = []
    for slug, coin, kind, start, end, op, fee, vol, o, L in W:
        up = o[:, 1] > .5; t = o[:, 0]; s = 1; f = lambda p: 1 - p; sell = up; a, b = f(o[:, 2]), f(o[:, 3]); live = {p: [None, None, False] for p, _ in lad}
        for k in range(len(t)):
            tk = t[k] - 3
            if tk >= end: break
            best = a[k] if sell[k] else a[k] - .01; hits = []
            if sell[k] and tk >= start:
                for p, u in lad:
                    z = live[p]
                    if z[2] or b[k] > p - .01 + 1e-6: continue
                    S = z[0] is not None and tk - z[0] >= sett and best >= p + gap - 1e-9; ok = S if strict else (best >= p + gap - 1e-9 or z[0] is not None and tk - z[0] >= sett and (z[1] is None or tk - z[1] <= pull))
                    if ok: hits.append((p, u, S))
            if hits:
                lv = L.get(k); lv = [(float(b[k]), float(o[k, 4]))] if lv is None else [(float(f(x)), float(y)) for x, y in lv]; used = 0.
                xs = [None]
                for p, u, S in sorted(hits, reverse=True):
                    q = min(max(5, math.floor(u / p + 1e-9)), sum(y for x, y in lv if x <= p - .01 + 1e-6) - used)
                    if q < 1: continue
                    used += q; live[p][2] = True; gain = None
                    for j in range(k + 1, len(t)):
                        if t[j] - 3 >= end: break
                        if sell[j] and t[j] > t[k] + 3 and a[j] >= back * best - 1e-9 and a[j] * o[j, 4] >= 1: gain, out = q * (a[j] - .01 - fee * a[j] * (1 - a[j]) - p), t[j]; break
                    held = q * (op[s] - p); R.append((tk, p, q * p, held if gain is None else gain, end if gain is None else out, slug, slug.rsplit("-", 1)[0], best, "S" if S else "W", held, vol, q, end))
            for p, u in lad:
                z = live[p]
                if best >= p + gap - 1e-9: z[1] = None; z[0] = tk if z[0] is None else z[0]
                elif best < p + gap - slack - 1e-9:
                    if z[1] is None: z[1] = tk
                    if tk - z[1] >= pull: z[0] = None
    return sorted(R)
def job(a): W, kw = a; return run2(W, **kw)
def load(A0, Z0, p):
    seen = {}
    for f in sorted(glob.glob("t_wxmid_*.pkl")) + sorted(glob.glob("t_weather_*.pkl")):
        if A0 <= f[-14:-4] <= Z0: seen.setdefault(f[-14:-4], f)
    X = p.map(prep, [seen[k] for k in sorted(seen)], chunksize=2); return len(seen), [w for _, x in X for w in x if w[2] in ("highest temp.", "lowest temp.")]
if __name__ == "__main__":
    with Pool(3) as p:
        d, W = load("2026-04-01", "2026-12-24", p)
        for nm, kw in (("S", dict(strict=True)), ("SW", dict(strict=False))):
            R = sorted(y for x in p.map(job, [(W[i::12], kw) for i in range(12)]) for y in x); pickle.dump(R, open(f"wx_rows_{nm}.pkl", "wb")); print(nm, len(R), "rungs", f"${sum(r[2] for r in R) / d:.1f} -> {sum(r[3] for r in R) / d:+.2f} a day; money held {np.average([r[4] - r[0] for r in R], weights=[r[2] for r in R]) / 3600:.1f} h; sold back {np.mean([r[4] < r[12] for r in R]):.0%}")
