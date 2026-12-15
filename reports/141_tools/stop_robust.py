"""reports/141: is "sell when our side trades at <= X" robust for live-like early entries?
Entries: first public purchase of a window 115-300 s before the end at 0.98-0.99 with Binance z_h >= ZB (60 s sigma),
at most M = 3 open windows a slot, SH shares. Public tape only (no wallet is read or printed).
Sale models after the trigger (first value <= X after the entry; value = our side's trade price or 1 - the other side's):
  first : all shares at the first bid trade >= trigger + DELAY s (reports/114 together15.py)
  depth : the bid trades from trigger + DELAY s on, in time order, are taken until SH shares are sold (VWAP); what is left
          by the end - 2 s is held to the resolution
Day stop (per UTC day of the decision): none | any (realized loss > $3 ends the day: the live rule) | held (only a held
loss ends the day; a sale does not) | lim25 (the day's realized P&L <= -$25 ends it).
    python -I stop_robust.py ROWS_H.parquet TAPE_DIR [ROWS_H.parquet TAPE_DIR ...]"""
import collections
import json
import os
import sys

import numpy as np
import pandas as pd

LO, HI, X0, X1 = 0.98, 0.99, 115, 300
RATE, DELAY, SH, M = 0.07, 2, 50, 3
ZB = float(os.environ.get("ZB", "2.5"))
COINS = tuple(os.environ.get("COINS", "eth,sol,xrp").split(","))


def fee(p):
    return RATE * p * (1 - p)


def load(pairs):
    out = []
    for rows, tape in pairs:
        R = pd.read_parquet(rows)
        R = R[(R.kind == "15m") & R.asset.isin(COINS)].drop_duplicates(["slug", "tb", "side", "price", "size"])
        d = R[(R.x >= X0) & (R.x <= X1) & (R.price >= LO - 1e-9) & (R.price <= HI + 1e-9) & (R.z_h >= ZB)]
        E = d.sort_values("tb").groupby("slug").head(1).copy()
        TR = json.load(open(os.path.join(tape, "trades.json")))
        paths = {}
        for _, e in E.iterrows():
            pa = []
            for ts, sd, oc, size, p, _w in sorted(TR.get(e.slug, []), key=lambda r: r[0]):
                if ts <= e.tb or ts > e.end:
                    continue
                v = p if oc == e.side else 1 - p
                bid = (p if sd == "S" else None) if oc == e.side else (1 - p if sd == "B" else None)
                pa.append((ts, v, bid, float(size)))
            paths[e.slug] = pa
        E["path"] = E.slug.map(paths)
        out.append(E)
    return pd.concat(out)


def outcome(e, X, model):
    """(pnl per entry in $, sold?, time the result is known)"""
    buy = e.price + fee(e.price)
    win = bool(e.won)
    held = SH * ((1.0 if win else 0.0) - buy)
    if X is None:
        return held, False, e.end
    pa = e.path
    trig = next((ts for ts, v, _b, _s in pa if v <= X), None)
    if trig is None:
        return held, False, e.end
    bids = [(ts, b, s) for ts, _v, b, s in pa if b is not None and ts >= trig + DELAY and ts <= e.end - 2]
    if not bids:
        return held, False, e.end
    if model == "first":
        b = bids[0][1]
        return SH * (b - fee(b) - buy), True, bids[0][0]
    left, cash, t_last = float(SH), 0.0, bids[0][0]
    for ts, b, s in bids:
        q = min(left, s)
        cash += q * (b - fee(b))
        left -= q
        t_last = ts
        if left <= 1e-9:
            break
    cash += left * (1.0 if win else 0.0)
    return cash - SH * buy, True, (t_last if left <= 1e-9 else e.end)


def run(E, X, model, stop):
    E = E.sort_values("tb")
    res = []
    day_pnl = collections.defaultdict(float)     # realized by the decision day
    events = collections.defaultdict(list)       # day -> [(time known, pnl, sold)]
    stopped_at = {}
    open_slot = collections.Counter()
    for _, e in E.iterrows():
        day = int(e.tb // 86400)
        t_stop = stopped_at.get(day)
        if t_stop is not None and e.tb >= t_stop:
            continue
        if open_slot[e.start] >= M:
            continue
        open_slot[e.start] += 1
        pnl, sold, t_known = outcome(e, X, model)
        res.append(dict(slug=e.slug, asset=e.asset, start=e.start, day=day, won=bool(e.won), pnl=pnl, sold=sold))
        if stop == "none":
            continue
        events[day].append((t_known, pnl, sold))
        ev = sorted(events[day])
        cum, t_hit = 0.0, None
        for t, p, s in ev:
            cum += p
            hit = ((stop == "any" and p < -3) or (stop == "held" and p < -3 and not s) or (stop == "lim25" and cum <= -25))
            if hit:
                t_hit = t
                break
        if t_hit is not None:
            stopped_at[day] = min(stopped_at.get(day, t_hit), t_hit)
    return pd.DataFrame(res)


def show(name, r):
    slot = r.groupby("start").pnl.sum()
    dayp = r.groupby("day").pnl.sum()
    held_lost = int(((~r.won) & (~r.sold)).sum())
    sold = int(r.sold.sum())
    sold_w = int((r.sold & r.won).sum())
    print(f"  {name:<22} n {len(r):4d}  held lost {held_lost:2d}  sold {sold:3d} (winners {sold_w:3d})  "
          f"total ${r.pnl.sum():+8.2f}  c/sh {100 * r.pnl.sum() / SH / max(1, len(r)):+5.2f}  worst slot ${slot.min():+7.2f}  "
          f"worst day ${dayp.min():+7.2f}  days<0 {int((dayp < 0).sum()):2d}/{len(dayp)}")


def main(a):
    pairs = list(zip(a[0::2], a[1::2]))
    E = load(pairs)
    E["month"] = np.where(E.tb < 1794787200, "16 Oct-15 Nov", "16 Nov-13 Dec")    # 1794787200 = 16 Nov 2026 00:00 UTC
    print(f"z_h >= {ZB}, coins {COINS}, {SH} shares, M {M}")
    for mo, g in E.groupby("month"):
        print(f"\n== {mo}: {len(g)} candidate entries, lost {int((~g.won).sum())}")
        for stop in ("none", "any", "held", "lim25"):
            show(f"hold   day stop {stop}", run(g, None, "first", stop))
            for model in ("first", "depth"):
                show(f"0.80 {model:<5} stop {stop}", run(g, 0.80, model, stop))
        r0, r1 = run(g, None, "first", "none"), run(g, 0.80, "depth", "none")
        wk = pd.DataFrame({"hold": r0.groupby(r0.day // 7).pnl.sum(), "stop0.8_depth": r1.groupby(r1.day // 7).pnl.sum()})
        wk["diff"] = wk["stop0.8_depth"] - wk["hold"]
        print("  by week (no day stop):\n" + wk.round(2).to_string())
        cs = r1.groupby("asset").pnl.sum() - r0.groupby("asset").pnl.sum()
        print("  stop minus hold by coin:", cs.round(2).to_dict())


if __name__ == "__main__":
    main(sys.argv[1:])
