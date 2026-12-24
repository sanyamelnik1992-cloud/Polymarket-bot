"""Every moment in the raw feed of the hourly ladders at which an ask (at least 5 shares, 0.20-0.79) stands >= EDGE after the fee under its chance by history:
how long does it stand, who ends it (a taker, the maker, or the Binance price), and what is the side worth later? Rule and table = pmbot/bot/hours.py.
usage: replay_ws.py REPO WSDIR RECDIR OUT.pkl [edge]    Binance: our own ticks recorded on the same clock, sigma from 1 m klines."""
import glob
import gzip
import json
import math
import os
import sys
import time
import urllib.request

import numpy as np
import pandas as pd
REPO, WS, REC, OUT = sys.argv[1:5]
EDGE = float(sys.argv[5]) if len(sys.argv) > 5 else 0.03
sys.path.insert(0, REPO)
from pmbot.bot.daily import table_sigma  # noqa: E402
from pmbot.bot.hours import HourTable, cap_of, us_hour  # noqa: E402
T = HourTable(f"{REPO}/config/hourly_tables.npz")
OFFS = (50, 100, 200, 300, 500, 1000, 2000, 5000)
MARKS = (10, 60, 300, 900)


def lines(pat):
    for f in sorted(glob.glob(pat)):
        with (gzip.open(f, "rt") if f.endswith("gz") else open(f)) as h:
            yield from h


def klines(sym, itv, step, t0, t1):
    o = {}
    while t0 < t1:
        u = f"https://data-api.binance.vision/api/v3/klines?symbol={sym}&interval={itv}&startTime={t0*1000}&limit=1000"
        r = json.load(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (compatible; research-script)"}), timeout=20))
        if not r:
            break
        for k in r:
            o[int(k[0]) // 1000] = float(k[4])
        t0 = int(r[-1][0]) // 1000 + step
        if len(r) < 1000:
            break
    return o


meta = {}
for x in lines(f"{REC}/meta.jsonl"):
    m = json.loads(x)
    meta[m["t"]] = (m["coin"], float(m["K"]), int(m["E"]))
ev, BN = [], {"btc": [], "eth": []}
for x in lines(f"{WS}/raw-*.txt*"):
    p = x.split(" ", 2)
    if len(p) < 3:
        continue
    try:
        rx = int(float(p[0]) * 1000)
        if p[1] == "B":
            c, b, a = p[2].split()
            BN[c].append((rx, (float(b) + float(a)) / 2))
            continue
        d = json.loads(p[2])
    except ValueError:
        continue
    for y in d if isinstance(d, list) else [d]:
        ev.append((rx, y))
ev.sort(key=lambda z: z[0])
BNT = {c: [z[0] for z in v] for c, v in BN.items()}
gaps = [(a[0], b[0]) for a, b in zip(ev, ev[1:]) if b[0] - a[0] > 20000]
t0, t1 = ev[0][0] // 1000, ev[-1][0] // 1000
import bisect


def px(c, rx):
    """our Binance mid at rx; None when the newest one is older than 3 s (a break of the recorder)"""
    i = bisect.bisect_right(BNT[c], rx) - 1
    return BN[c][i][1] if i >= 0 and rx - BNT[c][i] <= 3000 else None


SG = {}
for c, s in (("btc", "BTCUSDT"), ("eth", "ETHUSDT")):
    k = klines(s, "1m", 60, t0 // 60 * 60 - 7 * 3600, t1 + 60)
    ts = np.array(sorted(k))
    cl = [k[int(q)] for q in ts]
    SG[c] = {int(q): table_sigma(cl[i - 360:i + 1]) for i, q in enumerate(ts) if i >= 360}      # known from q + 60 on
print("events", len(ev), "from", time.strftime("%H:%M:%S", time.gmtime(t0)), "to", time.strftime("%H:%M:%S", time.gmtime(t1)), "breaks", [(time.strftime("%H:%M:%S", time.gmtime(a // 1000)), time.strftime("%H:%M:%S", time.gmtime(b // 1000))) for a, b in gaps], flush=True)
bids, asks = {}, {}
hist = {}                                  # (token, side) -> [(rx, {price: size} of asks <= 0.85)] compact history
mids = {}                                  # token -> [(rx, bid, ask)]
trades = {}                                # (token, side) -> [(rx, price, size)]
open_, eps = {}, []


def fair(tok, rx):
    c, K, E = meta[tok]
    sec = rx // 1000
    S, sg = px(c, rx), SG[c].get(sec // 60 * 60 - 60)
    tau = E - rx / 1000
    if not S or not sg or tau < 120 or tau > 3600:
        return None
    return T.p_yes(K, S, sg, tau, us_hour(E))


def side_asks(tok, side):
    return asks[tok] if side == "Y" else {round(1 - p, 4): q for p, q in bids[tok].items()}


def check(tok, rx, why):
    py = fair(tok, rx)
    for side in ("Y", "N"):
        key = (tok, side)
        ok = False
        if py is not None:
            f = py if side == "Y" else 1 - py
            cap = cap_of(f, EDGE, 0.20, 0.79)
            if cap:
                a = side_asks(tok, side)
                av = sum(q for p, q in a.items() if 0.20 - 1e-9 <= p <= cap + 1e-9)
                best = min(a) if a else None
                ok = av >= 5 and best is not None and best >= 0.20 - 1e-9 and best <= cap + 1e-9
        if ok and key not in open_:
            open_[key] = dict(tok=tok, side=side, t=rx, why=why, f=f, cap=cap, best=best, av=av)
        elif not ok and key in open_:
            e = open_.pop(key)
            e["t_end"], e["end"] = rx, why
            eps.append(e)


last_sec = 0
prev = None
for rx, x in ev:
    if prev is not None and rx - prev > 20000:
        bids.clear(); asks.clear(); open_.clear()
    prev = rx
    if rx // 1000 != last_sec:
        last_sec = rx // 1000
        for tok in list(asks):
            check(tok, rx, "price")
    k = x.get("event_type")
    if k == "book" and x["asset_id"] in meta:
        tok = x["asset_id"]
        bids[tok] = {float(q["price"]): float(q["size"]) for q in x["bids"]}
        asks[tok] = {float(q["price"]): float(q["size"]) for q in x["asks"]}
        touched = [tok]
    elif k == "price_change":
        touched = []
        for c in x["price_changes"]:
            tok = c["asset_id"]
            if tok not in meta or tok not in bids:
                continue
            b = bids[tok] if c["side"] == "BUY" else asks[tok]
            p, q = float(c["price"]), float(c["size"])
            if q <= 0:
                b.pop(p, None)
            else:
                b[p] = q
            touched.append(tok)
    elif k == "last_trade_price" and x["asset_id"] in meta:
        tok, p, q = x["asset_id"], float(x["price"]), float(x["size"])
        s = ("Y", p) if x["side"] == "BUY" else ("N", round(1 - p, 4))
        trades.setdefault((tok, s[0]), []).append((rx, s[1], q))
        continue
    else:
        continue
    for tok in set(touched):
        for side in ("Y", "N"):
            hist.setdefault((tok, side), []).append((rx, {p: q for p, q in side_asks(tok, side).items() if p <= 0.80}))
        bb, ba = max(bids[tok], default=0.0), min(asks[tok], default=1.0)
        h = mids.setdefault(tok, [])
        if not h or h[-1][1:] != (bb, ba):
            h.append((rx, bb, ba))
        check(tok, rx, "book")
for key, e in open_.items():
    e["t_end"], e["end"] = t1 * 1000, "still"
    eps.append(e)


def at(h, rx):
    lo, hi = 0, len(h)
    while lo < hi:
        m = (lo + hi) // 2
        if h[m][0] <= rx:
            lo = m + 1
        else:
            hi = m
    return h[lo - 1] if lo else None


R = []
for e in eps:
    tok, side = e["tok"], e["side"]
    c, K, E = meta[tok]
    r = dict(tok=tok[-8:], c=c, K=K, E=E, side=side, t=e["t"], dur=e["t_end"] - e["t"], why=e["why"], end=e["end"], f=e["f"], cap=e["cap"], best=e["best"], av=e["av"], tau=E - e["t"] / 1000)
    m = at(mids[tok], e["t"])
    r["bid"], r["ask"] = (m[1], m[2]) if side == "Y" else (round(1 - m[2], 4), round(1 - m[1], 4))
    for off in OFFS:
        h = at(hist[tok, side], e["t"] + off)
        r[f"a{off}"] = sum(q for p, q in h[1].items() if p <= e["cap"] + 1e-9) if e["t"] + off <= t1 * 1000 else np.nan
    h = at(hist[tok, side], e["t"] + 100)                              # what a 10-share order that arrives after 100 ms would pay
    got = cost = 0.0
    for p in sorted(h[1]):
        if p <= e["cap"] + 1e-9 and got < 10:
            q = min(h[1][p], 10 - got)
            got, cost = got + q, cost + q * p
    r["got"], r["pay"] = got, cost / got if got else np.nan
    for off in MARKS:
        if e["t"] + off * 1000 <= t1 * 1000 and e["t"] / 1000 + off < E - 5:
            m = at(mids[tok], e["t"] + off * 1000)
            y = (m[1] + m[2]) / 2
            r[f"m{off}"] = y if side == "Y" else 1 - y
    r["taken"] = sum(q for a, p, q in trades.get((tok, side), []) if e["t"] - 50 <= a <= e["t_end"] + 200 and p <= e["cap"] + 1e-9)
    cl = px(c, E * 1000 - 1) if E <= t1 else None
    r["won"] = np.nan if cl is None else float((cl > K) == (side == "Y"))
    R.append(r)
d = pd.DataFrame(R).sort_values("t")
d.to_pickle(OUT)
print(f"episodes {len(d)} in {d.tok.nunique()} markets")
if len(d):
    print("duration ms, percentiles 10 25 50 75 90:", np.percentile(d.dur, (10, 25, 50, 75, 90)).round().tolist())
    print("began by", d.why.value_counts().to_dict(), "ended by", d.end.value_counts().to_dict(), "| a taker bought during it:", int((d.taken > 0).sum()))
    print("still >= 5 shares after ms:", {o: f"{100*(d[f'a{o}'] >= 5).mean():.0f}%" for o in OFFS})
    q = d.sort_values("t").copy()
    q["g"] = q.tok + q.side
    keep, last = [], {}
    for g, t in zip(q.g, q.t):
        ok = t - last.get(g, -1e12) >= 60000
        keep.append(ok)
        if ok:
            last[g] = t
    q = q[keep]

    for _o in MARKS:
        if f"m{_o}" not in q:
            q[f"m{_o}"] = np.nan

    def line(nm, z):
        if not len(z):
            return
        s = f"  {nm:34s} n {len(z):4d} markets {z.tok.nunique():3d} table {100*(z.f - z.best).mean():+5.1f} c"
        for o in MARKS:
            v = 100 * (z[f"m{o}"] - z.pay.fillna(z.best)).dropna()
            if not len(v):
                continue
            s += f" | {o} s {v.mean():+5.1f} c" + (f" (t {v.mean()/(v.std()/len(v)**.5):+.1f})" if len(v) > 3 and v.std() > 0 else "")
        w = z.dropna(subset=["won"])
        if len(w):
            pp = w.pay.fillna(w.best)
            s += f" | ended {len(w)}: won {int(w.won.sum())}, {100*(w.won - pp - .01*pp*(1-pp)).mean():+.1f} c"
        print(s)
    line("one a market side a minute", q)
    line("filled after 100 ms (>= 5 sh)", q[q.got >= 5])
    line("NOT filled after 100 ms", q[q.got < 5])
    line("filled, spread <= 6 c", q[(q.got >= 5) & (q.ask - q.bid <= .06)])
    line("filled, spread > 6 c", q[(q.got >= 5) & (q.ask - q.bid > .06)])
    line("filled, began by the book", q[(q.got >= 5) & (q.why == "book")])
    line("filled, began by the price", q[(q.got >= 5) & (q.why == "price")])
    mid = (q.bid + q.ask) / 2
    pay = q.pay.fillna(q.best)
    be = 0.5 * q.f + 0.5 * mid - pay - .01 * pay * (1 - pay)
    line("filled, half table half mid >= 0", q[(q.got >= 5) & (be >= 0)])
    line("filled, half table half mid < 0", q[(q.got >= 5) & (be < 0)])
