"""The whole life of the temperature markets: the tape until two hours after the listed end and the late one put together; the bot's ladder "No" 12 / 6 / 3 at $4 / 8 / 8, bids until LATE hours after the listed end.
python wx_all.py FROM TO [LATE hours]"""
import calendar, collections, glob, os, pickle, sys, time, numpy as np
from multiprocessing import Pool
import an
from wx_run2 import job
LAD = ((.12, 4.), (.06, 8.), (.03, 8.))
def prep_all(a):
    day, f, g, late = a; L, R = pickle.load(open(f, "rb")); R2 = pickle.load(open(g, "rb"))[1] if os.path.exists(g) else {}; out = []
    for m in L:
        if not m["slug"].startswith(("highest-temp", "lowest-temp")): continue
        P = []
        for r, late_part in ((R, False), (R2, True)):
            if m["cid"] in r:
                o, lv = r[m["cid"]]; cut = m["end"] + 7200; keep = o[:, 0] > cut if late_part else o[:, 0] <= cut; ix = np.flatnonzero(keep); new = {int(k): i for i, k in enumerate(ix)}; P.append((o[ix], {new[k]: v for k, v in lv.items() if k in new}))
        if not P: continue
        o = np.concatenate([x[0] for x in P]); lv = dict(P[0][1])
        if len(P) > 1: lv.update({k + len(P[0][0]): v for k, v in P[1][1].items()})
        if not len(o): continue
        q = np.argsort(o[:, 0], kind="stable"); back = np.empty(len(q), int); back[q] = np.arange(len(q)); o = o[q]; lv = {int(back[k]): v for k, v in lv.items()}; end = min(m["closed"] or m["end"], m["end"] + late * 3600)
        out.append((m["slug"], an.coin(m), "t", m["start"], end, m["op"], m["fee"], m["vol"], o, lv, m["end"], m["closed"] or m["end"]))
    return out
def load_all(A0, Z0, p, late=24.):
    seen = {}
    for f in sorted(glob.glob("t_wxmid_*.pkl")) + sorted(glob.glob("t_weather_*.pkl")):
        if A0 <= f[-14:-4] <= Z0: seen.setdefault(f[-14:-4], f)
    return len(seen), [w for x in p.map(prep_all, [(d, seen[d], f"t_wxlate_{d}.pkl", late) for d in sorted(seen)], chunksize=2) for w in x]
def big(W): return [w[:10] for w in W if np.any(np.abs(w[8][:, 2] - w[8][:, 3]) >= .1)]
def tt(z):
    ev = collections.Counter()
    for r in z: ev[r[6]] += r[3]
    e = np.array(list(ev.values())); return e.sum() / np.sqrt((e ** 2).sum()) if len(e) else 0.
if __name__ == "__main__":
    from wx_purse import go
    A0, Z0 = sys.argv[1:3]; late = float(sys.argv[3]) if len(sys.argv) > 3 else 24.; ts = lambda d: calendar.timegm(time.strptime(d, "%Y-%m-%d")); t0, t1 = ts(A0), ts(Z0) + 86400
    with Pool(3) as p:
        D, W = load_all(A0, Z0, p, late); B = big(W); print(A0, Z0, D, "days", len(W), "markets", len(B), "with an order over 10 c; bids until", late, "h after the listed end")
        for mode, kw in (("S", dict(strict=True)), ("SW", dict(strict=False))):
            R = sorted(y for x in p.map(job, [(B[i::9], dict(lad=LAD, **kw)) for i in range(9)]) for y in x); pickle.dump(R, open(f"wx_all_{mode}_{A0}.pkl", "wb")); c, g = sum(r[2] for r in R), sum(r[3] for r in R)
            print(f"{mode:2s} {len(R)} rungs ${c / D:.2f} -> {g / D:+.2f} a day ({g / c:+.0%}, t by event {tt(R):.1f})", {m: f"{sum(r[2] for r in z) / n:.1f} -> {sum(r[3] for r in z) / n:+.1f}" for m, n in (("Aug", 31), ("Sep", 30), ("Oct", 31), ("Nov", 30), ("Dec", 24)) for z in [[r for r in R if time.strftime("%b", time.gmtime(r[0])) == m]] if z})
            for catch, half in ((1., False), (.5, True), (.3, True)):
                X = [go(R, 40., 15., catch, half, s, a, a + 14 * 86400, 2) for a in np.arange(t0, t1 - 14 * 86400, 86400) for s in range(4 if catch < 1 else 1)]; g = np.array([x[0] for x in X])
                print(f"      caught {catch:.0%}{', half of each gain' if half else ''}: 14 days {g.mean():+.1f} = {g.mean() / 14:+.2f} a day, median {np.median(g):+.1f}, in the red {np.mean(g < 0):.0%}, at the stop {np.mean(g <= -11):.0%}")
