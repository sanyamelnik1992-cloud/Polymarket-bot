"""May the bids of the middle and the upper ladder stay when the price of their side sinks a little under the line (orders are short, quotes flicker)? A bid is armed at best >= p + gap; every purchase with the lowest price of
the side since then. python slack_top.py -> slack_top.pkl"""
import sys; sys.path[:0] = ["/home/user/Polymarket-bot/reports/193_tools", "/home/user/Polymarket-bot/reports/191_tools"]
import glob, json, pickle
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import rule as R
from common import ts
WS = [f"w{k}" for k in (36, 37, 38, 39, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52)]
OUT = {"ufc", "mma", "boxing", "mlb", "nba", "zuffa"}
DS = [(.12, .42), (.20, .50), (.30, .50), (.40, .60), (.50, .70), (.60, .80)]
def job(a_):
    ev, files = a_; I = {}
    for e in json.load(open(ev)):
        sp = e[0].split("-")[0]
        if sp in OUT: continue
        for m in e[5]:
            s = R.start(e, m)
            if s and m[8] not in ("tennis_completed_match", "soccer_exact_score") and (m[5] or 0) < 1e6 and sorted(map(str, m[4])) == ["0", "1"]: I[m[0]] = (s, sp, [float(x) for x in m[4]], e[1], ts(m[3]) or 9e18, m[8])
    out = []
    for f in files:
        for c, (z, lv) in pickle.load(open(f, "rb")).items():
            if c not in I: continue
            st, sp, pay, eid, closed, ty = I[c]; n = len(z); a = z[::-1]; o = np.argsort(a[:, 0], kind="stable"); a = a[o]; back = np.empty(n, int); back[o] = np.arange(n); L = {int(back[n - 1 - int(k)]): v for k, v in lv.items()}; cum = np.cumsum(a[:, 4]) - a[:, 4]
            for s in (0, 1):
                sell = (a[:, 1] < .5) == (s == 0); pr = np.where(sell, a[:, 2] if s == 0 else 1 - a[:, 2], (a[:, 2] if s == 0 else 1 - a[:, 2]) - .02); low = a[:, 3] if s == 0 else np.round(1 - a[:, 3], 5)
                Z = [[False, 1.] for _ in DS]; pend, cur = [], -1.
                for i in np.flatnonzero((a[:, 0] >= st - 3600) & (a[:, 0] < st + 14 * 3600)):
                    t = a[i, 0]
                    if t > cur:
                        for x in pend:
                            for z_, (_, lo) in zip(Z, DS):
                                if lo - 1e-9 <= x <= .985: z_[0], z_[1] = True, 1.
                                elif z_[0]: z_[1] = min(z_[1], x)
                        pend, cur = [], t
                    if sell[i] and t >= st:
                        first = pr[i]; before = max([first] + pend) if pend else first
                        for z_, (p, lo) in zip(Z, DS):
                            if not z_[0] or low[i] > p - .01 + 1e-9 or min(z_[1], before) < lo - .21: continue
                            P = L.get(int(i))
                            if first <= p - .01 + 1e-9: got = a[i, 4]
                            elif P is not None: x = P[:, 0].astype(float) if s == 0 else 1 - P[:, 0].astype(float); got = float(P[x <= p - .01 + 1e-6, 1].sum())
                            else: got = a[i, 4] * .5
                            if got >= 1: out.append((p, float(t), float(got), pay[s], eid, sp, c, s, float(before), float(min(z_[1], before)), "S" if not pend or before <= first + 1e-9 else "W", closed, ty, (t - st) / 60, float(cum[i])))
                    pend.append(pr[i])
    return out
if __name__ == "__main__":
    A = [(f"games/{w}.json", sorted(glob.glob(f"games/{w}/orders/*.pkl"))[k::2]) for w in WS for k in (0, 1)]
    with ProcessPoolExecutor(3) as ex: Z = [x for z in ex.map(job, A) for x in z]
    pickle.dump(Z, open("slack_top.pkl", "wb")); print(len(Z))
