"""The fixed cheap bids in the weather markets of Oct 2025 - Mar 2026 on REAL BOOKS (best prices, every change, ms). A bid at p rests when the best bid of its side has stood 20 c above it for 3 s; its cancel
works LAT s after the best bid came nearer than 18 c. Bought ("proven"): a public order whose levels reach p - 1 c or lower AND the best bid in the book fell under p at that moment while the bid still rested.
Sold at the best bid 0.4 s after it is back at 90 % of the price before, else paid out. python wxbk.py"""
import bisect, collections, glob, json, math, os, pickle, sys, time
import numpy as np
from multiprocessing import Pool
sys.path[:0] = ["/home/user/Polymarket-bot/reports/191_tools"]
from common import t_by
RS = tuple((p, 5. if p >= .12 else 10.) for p in (.60, .50, .40, .30, .20, .12, .06, .03)); LATS = (.05, .15, .5, 1., 2.); FEE = float(os.environ.get("FEE", "0.05"))
def load():
    global B, T, IX
    B = [np.load(f"wxbooks/{n}.npy", mmap_mode="r") for n in "tcba"]; T = json.load(open("wxbooks/tokens.json")); c = np.asarray(B[1]); u, i = np.unique(c, return_index=True); IX = {T[x][2]: (int(a), int(b)) for x, a, b in zip(u, i, np.append(i[1:], len(c)))}
def lives(near, t, sett, lat):
    """[(from, to)] in which a bid rests: from `sett` after the price came up, to `lat` after it came too near (a dip shorter than lat is not seen)"""
    out, up, since, nr = [], None, None, None
    for x, n in zip(t, near):                                  # n: 1 far enough, -1 too near, 0 between
        if n == -1:
            if nr is None: nr = x
            if up is not None and since is None and x < up + sett: up = None
            if since is None: up = None
        else:
            if nr is not None and since is not None and x - nr >= lat: out.append((since, nr + lat)); since = up = None
            nr = None
        if since is None and n == 1 and up is None: up = x
        if since is None and up is not None and nr is None and x - up >= sett: since = up + sett
        if since is not None and nr is not None and x - nr >= lat: out.append((since, nr + lat)); since = up = None
    if since is not None: out.append((since, (nr + lat) if nr is not None else t[-1] + 60))
    elif up is not None and nr is None: out.append((up + sett, t[-1] + 60))
    return out
def one(f):
    L, R = pickle.load(open(f, "rb")); out = []
    for m in L:
        if m["cid"] not in IX or m["cid"] not in R: continue
        i, j = IX[m["cid"]]; o, lv = R[m["cid"]]; tt, b0, a0 = np.asarray(B[0][i:j]) / 1000., np.asarray(B[2][i:j], float), np.asarray(B[3][i:j], float)
        if len(tt) < 10: continue
        for s in (0, 1):
            bb = np.round(b0 if s == 0 else 1 - a0, 4); big = []
            for k in range(len(o)):
                if (o[k, 1] > .5) != (s == 1): continue
                w = o[k, 3] if s == 0 else 1 - o[k, 3]
                if w > .59 + 1e-6: continue
                l = lv.get(k); l = [(float(w), float(o[k, 4]))] if l is None else [(float(x) if s == 0 else 1 - float(x), float(y)) for x, y in l]; first = o[k, 2] if s == 0 else 1 - o[k, 2]; big.append((o[k, 0], l, first))
            if not big: continue
            for p, usd in RS:
                hits = []
                for T0, l, first in big:                                              # book moments near the order where the best bid falls under our price
                    n = sum(y for x, y in l if x <= p - .01 + 1e-6)
                    if n < 1: continue
                    a, z = np.searchsorted(tt, T0 - 9), np.searchsorted(tt, T0 + 1.5); q = next((q for q in range(max(a, 1), z) if bb[q] < p - 1e-6 and bb[q - 1] >= p - 1e-6), None)
                    hits.append((T0, n, q, first))
                if not hits: continue
                far = np.where(bb >= p + .2 - 1e-6, 1, np.where(bb < p + .18 - 1e-6, -1, 0))
                for lat in LATS:
                    Z = lives(far, tt, 3., lat); done = -1.
                    for T0, n, q, first in hits:
                        if q is None: continue
                        x = tt[q]; r = next((z for z in Z if z[0] <= x <= z[1]), None)
                        if r is None or r[0] <= done: continue
                        done = r[1]; k = q
                        while k > 0 and bb[k] < p + .2 - 1e-6: k -= 1
                        old, num = bb[k], min(n, max(5, math.floor(usd / p + 1e-9))); c = np.flatnonzero((tt > x + 2) & (bb >= .9 * old - 1e-6) & (tt < (m["closed"] or 9e9))); sold = len(c) > 0
                        if sold: y = np.searchsorted(tt, tt[c[0]] + .4, side="right") - 1; v = bb[y]; res = v - FEE * v * (1 - v) - p; back = tt[c[0]] - x
                        else: res, back = m["op"][s] - p, None
                        out.append((lat, p, x, num * p, num * res, num * (m["op"][s] - p), m["ev"], m["slug"] + str(s), old, sold, back, (m["closed"] or m["end"]) - x, first, x - tt[k]))
    return out
def line(nm, P, w=34):
    if len(P) < 6: return print(f"{nm:{w}s}{len(P)} purchases")
    c, g, h = (np.array([x[i] for x in P]) for i in (3, 4, 5)); z = np.sort(g); print(f"{nm:{w}s}{len(P):5d} purchases ${c.sum():7.0f} in ${g.sum():+8.0f} ({100 * g.sum() / c.sum():+5.0f} %, t by event {t_by(g, [x[6] for x in P]):4.1f}), plus {np.mean(g > 0):3.0%} | held ${h.sum():+8.0f} (t {t_by(h, [x[6] for x in P]):4.1f}) | without 5 / 15 best {z[:-5].sum():+.0f} / {z[:-15].sum():+.0f}", flush=True)
if __name__ == "__main__":
    load(); F = sorted(glob.glob("t_wxold_*.pkl"), key=os.path.getsize, reverse=True)
    with Pool(3) as p: O = [y for x in p.imap_unordered(one, F, chunksize=1) for y in x]
    pickle.dump(O, open("wxbk_up.pkl", "wb")); ev = {m["ev"] for f in F for m in pickle.load(open(f, "rb"))[0]}; print(len(F), "days,", len(ev), "events; fee on a sale", FEE)
    for lat in LATS:
        P = [x for x in O if x[0] == lat]; line(f"gone after {lat} s", P)
        if False:
            for r, _ in RS: line(f"   {100 * r:.0f} c", [x for x in P if x[1] == r])
            for mo in sorted({time.strftime("%Y-%m", time.gmtime(x[2])) for x in P}): line("   " + mo, [x for x in P if time.strftime("%Y-%m", time.gmtime(x[2])) == mo])
            line("   Yes", [x for x in P if x[7][-1] == "0"]); line("   No", [x for x in P if x[7][-1] == "1"])
