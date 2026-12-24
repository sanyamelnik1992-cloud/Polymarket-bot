"""reports/167: did Binance alone agree with the REAL buys of the steps bot at the moment of the purchase, and where did the losers sit?

  python second_price.py REPO SETTLES.csv UNIT MINUTES BN_DIR TAPE.json [TAPE2.json ...]

REPO        a checkout (the bot's own lockmodel.second_opinion and tables are used)
SETTLES     time_utc,unit,mode,key,winner,up,down,cost,... (the union of the server-reports versions of settles.csv)
UNIT        pmbot-lock-15-live 15   or   pmbot-lock-live 5
BN_DIR      bn1s.py output; TAPE  tape.py output
The bot's buy is found on the public tape by its share count and price (buyers are running numbers, no addresses). The tape stamps are on-chain, 2-3 s
after the match, so the decision second = the stamp - LAG; every table is printed for several LAGs (a split that needs LAG 0-1 would be hindsight)."""
import calendar
import collections
import csv
import datetime
import json
import os
import sys

import numpy as np

REPO, SETTLES, UNIT, MIN, BN = sys.argv[1:6]
sys.path.insert(0, REPO)
from pmbot.lockmodel import ClSigma, Tables, second_opinion  # noqa: E402
TAB, DUR = Tables(os.path.join(REPO, "config", "lock_tables.npz")), int(MIN) * 60
SYM = {"btc": "BTCUSDT", "eth": "ETHUSDT", "sol": "SOLUSDT", "xrp": "XRPUSDT"}
DAYS = {}


def P(c, s):
    """Binance's price at second s = the close of the 1 s kline that opens at s - 1 (the last known one when it is missing)."""
    for q in range(s - 1, s - 600, -1):
        d = datetime.datetime.fromtimestamp(q, datetime.timezone.utc).date()
        k = (c, d)
        if k not in DAYS:
            p = f"{BN}/{SYM[c]}-{d}.npy"
            DAYS[k] = np.load(p) if os.path.exists(p) else np.full(86400, np.nan)
        v = DAYS[k][q - calendar.timegm(d.timetuple())]
        if v == v:
            return float(v)
    return None


def fee(p):
    return .07 * p * (1 - p)


def price(n, cost):
    lo, hi = 0., 1.
    for _ in range(60):
        m = (lo + hi) / 2
        lo, hi = (lo, m) if n * (m + fee(m)) > cost else (m, hi)
    return lo


def buys():
    tape, last, out, miss = {}, {}, [], 0
    for p in sys.argv[6:]:
        tape.update(json.load(open(p)))
    for r in csv.DictReader(open(SETTLES)):
        if r["unit"] == UNIT:
            last[r["key"]] = r
    for key, r in last.items():
        coin, ws = key.split("-")
        t = tape.get(f"{coin}-updown-{MIN}m-{ws}")
        up, dn, cost = float(r["up"]), float(r["down"]), float(r["cost"])
        if not t or up + dn <= 0:
            continue
        side, n, one = ("U" if up >= dn else "D"), max(up, dn), not (up and dn)
        px, by = price(n, cost), collections.defaultdict(list)
        for ts, sd, o, m, p, w in t["r"]:
            if sd == "B" and o == side:
                by[w].append((ts, m, p))
        hit = []
        for xs in by.values():
            m = sum(x[1] for x in xs)
            q = sum(x[1] * x[2] for x in xs) / m
            if abs(m - n) < .02 and (not one or abs(q - px) < .004):
                hit.append((abs(q - px), min(x[0] for x in xs), q))
        if not hit:
            miss += 1
            continue
        _, ts, px = min(hit)
        won = r["winner"] == ("Up" if side == "U" else "Down")
        out.append(dict(t=r["time_utc"], key=key, coin=coin, ws=int(ws), side=side, px=px, ts=ts, won=won, pl=won - px - fee(px)))
    print(f"{UNIT}: windows with a buy {len(last)}, found on the tape {len(out)}, not found {miss}")
    return out


def opinion(b, lag):
    T, s = b["ws"] + DUR - 300, b["ts"] - lag
    mids, o = {q: P(b["coin"], q + 1) for q in range(s - 3600, s)}, ClSigma()
    for q in range(s - 3600, s):
        o.on_print(q, mids[q])
    op = [P(b["coin"], q + 1) for q in range(b["ws"] - 62, b["ws"] - 2)]
    if None in op or not o.sigma():
        return None
    p = second_opinion(TAB, b["coin"], T, sum(op) / 60, s + .2, mids, P(b["coin"], s), max(o.sigma(), .5e-4))
    return p if p is None or b["side"] == "U" else 1 - p


def cell(y):
    if not y:
        return "   0                "
    lost = sum(not b["won"] for b in y)
    return f"{len(y):4d} /{lost:3d} lost {100 * sum(b['pl'] for b in y) / len(y):+6.2f} c"


B = [b for b in buys() if b["ts"] - 5 - (b["ws"] + DUR - 300) >= 233]
for lag in (3, 2, 4, 5, 8):
    for b in B:
        b["p2"] = opinion(b, lag)
    ok = [b for b in B if b["p2"] is not None]
    print(f"\nthe decision {lag} s before the stamp, {len(ok)} buys: at or above the threshold | below it")
    for th in (.88, .90, .92, .94):
        print(f"  {th:.2f}  {cell([b for b in ok if b['p2'] >= th])} | {cell([b for b in ok if b['p2'] < th])}")
    if lag == 3:
        print("  0.90 by period:")
        for a, z in (("2026-11-09", "2026-11-17"), ("2026-11-17", "2026-11-24"), ("2026-11-24", "2026-12-01"), ("2026-12-01", "2026-12-09"),
                     ("2026-12-09", "2026-12-15"), ("2026-12-15", "2027")):
            y = [b for b in ok if a <= b["t"] < z]
            print(f"  from {a}  {cell([b for b in y if b['p2'] >= .9])} | {cell([b for b in y if b['p2'] < .9])}")
        lost = [f"{b['key']} {b['side']} {b['px']:.3f} p2 {b['p2']:.3f}" for b in ok if not b["won"]]
        print("  lost:", "; ".join(lost))
